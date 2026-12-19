"""Restricted infrastructure-only client for MCP Atlassian."""

from __future__ import annotations

import asyncio
import inspect
import json
from contextlib import AsyncExitStack
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp.types import PaginatedRequestParams

from ...domain.errors import StorageUnavailableError

TOOL_ARGUMENTS = {
    "confluence_get_page": {
        "page_id",
        "title",
        "space_key",
        "include_metadata",
        "convert_to_markdown",
    },
    "confluence_get_page_children": {"parent_id", "start", "limit", "include_content"},
    "confluence_create_page": {"space_key", "title", "content", "parent_id", "content_format"},
    "confluence_update_page": {"page_id", "title", "content", "content_format"},
}


class AtlassianMCPClient:
    def __init__(
        self,
        url: str,
        *,
        token: str = "",
        timeout_seconds: int = 30,
        max_result_bytes: int = 10_000_000,
    ) -> None:
        self._url = url
        self._token = token
        self._timeout = timeout_seconds
        self._max_result_bytes = max_result_bytes
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def connect(self) -> None:
        if self._session is not None:
            return
        stack = AsyncExitStack()
        self._stack = stack
        try:
            headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
            client = create_mcp_http_client(headers=headers)
            client.timeout = type(client.timeout)(self._timeout, read=max(300, self._timeout))
            await stack.enter_async_context(client)
            options: dict[str, Any] = {"http_client": client}
            if "max_sse_event_size" in inspect.signature(streamable_http_client).parameters:
                options["max_sse_event_size"] = self._max_result_bytes * 2
            streams = await stack.enter_async_context(streamable_http_client(self._url, **options))
            session = await stack.enter_async_context(ClientSession(streams[0], streams[1]))
            await asyncio.wait_for(session.initialize(), self._timeout)
            tools = {}
            cursor = None
            seen = set()
            while True:
                pagination = (
                    {"params": PaginatedRequestParams(cursor=cursor)}
                    if "params" in inspect.signature(session.list_tools).parameters
                    else {"cursor": cursor}
                )
                result = await asyncio.wait_for(session.list_tools(**pagination), self._timeout)
                tools.update(
                    {
                        tool.name: getattr(tool, "input_schema", getattr(tool, "inputSchema", {}))
                        for tool in result.tools
                    }
                )
                cursor = getattr(result, "next_cursor", getattr(result, "nextCursor", None))
                if not cursor:
                    break
                if cursor in seen:
                    raise ValueError("Repeated discovery cursor.")
                seen.add(cursor)
            for name, arguments in TOOL_ARGUMENTS.items():
                schema = tools.get(name, {})
                properties = schema.get("properties", {})
                always_supplied = (
                    {"include_metadata", "convert_to_markdown"}
                    if name == "confluence_get_page"
                    else arguments
                )
                if (
                    not arguments.issubset(properties)
                    or set(schema.get("required", ())) - always_supplied
                ):
                    raise ValueError("Required Confluence tool schema is incompatible.")
                for argument in arguments:
                    parameter = properties[argument]
                    expected = (
                        "boolean"
                        if argument
                        in {"include_metadata", "convert_to_markdown", "include_content"}
                        else "integer"
                        if argument in {"start", "limit"}
                        else "string"
                    )
                    declared = parameter.get("type", [])
                    types = {declared} if isinstance(declared, str) else set(declared)
                    for alternative in parameter.get("anyOf", []):
                        declared = alternative.get("type", [])
                        types.update([declared] if isinstance(declared, str) else declared)
                    if expected not in types:
                        raise ValueError("Unsupported Confluence argument type.")
            self._session = session
        except BaseException as exc:
            await self.close()
            if isinstance(exc, Exception):
                raise StorageUnavailableError(
                    "Confluence report storage could not connect."
                ) from exc
            raise

    async def close(self) -> None:
        self._session = None
        stack, self._stack = self._stack, None
        if stack is not None:
            await stack.aclose()

    async def call(self, name: str, **arguments: Any) -> Any:
        if (
            name not in TOOL_ARGUMENTS
            or self._session is None
            or not arguments.keys() <= TOOL_ARGUMENTS[name]
        ):
            raise StorageUnavailableError("Confluence report storage is not connected.")
        try:
            result = await asyncio.wait_for(
                self._session.call_tool(name, arguments=arguments), self._timeout
            )
            if getattr(result, "is_error", getattr(result, "isError", False)):
                raise ValueError("MCP tool reported an error.")
            data = getattr(result, "structured_content", getattr(result, "structuredContent", None))
            if data is None:
                texts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
                text = "\n".join(texts)
                if len(text.encode("utf-8")) > self._max_result_bytes:
                    raise ValueError("MCP result exceeds the configured bound.")
                data = json.loads(text)
            if len(json.dumps(data).encode("utf-8")) > self._max_result_bytes:
                raise ValueError("MCP result exceeds the configured bound.")
            # FastMCP wraps string return values in structuredContent.result.
            if isinstance(data, dict) and set(data) == {"result"}:
                data = data["result"]
            if isinstance(data, str):
                data = json.loads(data)
            if not isinstance(data, (dict, list)):
                raise ValueError("Invalid Confluence result.")
            if isinstance(data, dict) and "error" in data:
                # MCP Atlassian explicitly distinguishes an exact-title miss from other failures.
                expected = (
                    f"Page with title '{arguments.get('title')}' not found "
                    f"in space '{arguments.get('space_key')}'."
                )
                if (
                    name == "confluence_get_page"
                    and "title" in arguments
                    and data["error"] == expected
                ):
                    return None
                raise ValueError("Confluence operation failed.")
            return data
        except Exception as exc:
            raise StorageUnavailableError("Confluence report storage operation failed.") from exc
