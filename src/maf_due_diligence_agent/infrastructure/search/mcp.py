from __future__ import annotations

import asyncio
import ipaddress
from typing import Any
from urllib.parse import urlsplit

from agent_framework import MCPStreamableHTTPTool

from ..config.settings import Settings


def _public_url(url: str) -> None:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise ValueError("Only public HTTP(S) URLs without credentials are allowed.")
    if host.lower() == "localhost" or host.lower().endswith((".localhost", ".local", ".internal")):
        raise ValueError("Private destinations are not allowed.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return
    if not address.is_global:
        raise ValueError("Private destinations are not allowed.")


class PublicResearchGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._connector: MCPStreamableHTTPTool | None = None
        self._fetch_urls_as_array = False

    @property
    def enabled(self) -> bool:
        return bool(self.settings.research_mcp_url)

    async def connect(self) -> None:
        if not self.enabled:
            return
        parsed = urlsplit(self.settings.research_mcp_url)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.scheme not in {"http", "https"}
            or (parsed.scheme == "http" and not local)
        ):
            raise ValueError(
                "Research MCP requires HTTPS (HTTP allowed only for local development)."
            )
        names = {self.settings.research_search_tool, self.settings.research_fetch_tool}
        if len(names) != 2 or not all(names):
            raise ValueError("Configure two distinct research tools.")
        headers = {}
        if self.settings.research_mcp_token:
            headers["Authorization"] = f"Bearer {self.settings.research_mcp_token}"
        self._connector = MCPStreamableHTTPTool(
            name="public-research",
            url=self.settings.research_mcp_url,
            allowed_tools=names,
            load_prompts=False,
            static_headers=headers,
            request_timeout=self.settings.research_timeout_seconds,
        )
        try:
            await self._connector.__aenter__()
            functions = {
                (function.additional_properties or {}).get(
                    "_mcp_remote_name", function.name
                ): function
                for function in self._connector.functions
            }
            if not names.issubset(functions):
                raise ValueError("Configured research search/fetch tools were not discovered.")
            fetch_urls_as_array = False
            for name, argument in (
                (self.settings.research_search_tool, self.settings.research_query_argument),
                (self.settings.research_fetch_tool, self.settings.research_url_argument),
            ):
                schema = functions[name].parameters()
                parameter = schema.get("properties", {}).get(argument, {})
                parameter_type = parameter.get("type")
                is_string = parameter_type == "string"
                is_string_array = (
                    parameter_type == "array"
                    and parameter.get("items", {}).get("type") == "string"
                )
                if name == self.settings.research_fetch_tool and is_string_array:
                    fetch_urls_as_array = True
                elif not is_string:
                    raise ValueError(
                        f"Research tool {name} has an unsupported argument {argument}."
                    )
                if set(schema.get("required", ())) - {argument}:
                    raise ValueError(f"Research tool {name} requires unsupported arguments.")
            self._fetch_urls_as_array = fetch_urls_as_array
        except BaseException:
            await self.close()
            raise

    async def close(self) -> None:
        connector, self._connector = self._connector, None
        if connector is not None:
            await connector.__aexit__(None, None, None)

    async def _call(self, name: str, argument: str, value: str | list[str]) -> str:
        if self._connector is None:
            return "Public web research is unavailable: no connected MCP research service."
        result = await asyncio.wait_for(
            self._connector.call_tool(name, **{argument: value}),
            timeout=self.settings.research_timeout_seconds,
        )
        text = (
            "\n".join(content.text for content in result if content.type == "text" and content.text)
            if isinstance(result, list)
            else result
        )
        if not text:
            return "Research service returned no readable text."
        limit = self.settings.research_max_result_chars
        return text if len(text) <= limit else text[:limit] + "\n[Research result truncated]"

    def tools(self) -> list[Any]:
        async def google_web_search(query: str) -> str:
            """Search public information only; never include confidential documents or secrets."""
            if not query.strip() or len(query) > 2000:
                raise ValueError("Public search query must contain 1-2000 characters.")
            return await self._call(
                self.settings.research_search_tool, self.settings.research_query_argument, query
            )

        async def web_fetch(url: str) -> str:
            """Read a public URL via MCP. The remote server must filter DNS and redirects."""
            _public_url(url)
            return await self._call(
                self.settings.research_fetch_tool,
                self.settings.research_url_argument,
                [url] if self._fetch_urls_as_array else url,
            )

        return [google_web_search, web_fetch]
