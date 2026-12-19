import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from maf_due_diligence_agent.domain.errors import StorageUnavailableError
from maf_due_diligence_agent.infrastructure.storage import atlassian_mcp as module


def tool_schemas():
    return [
        SimpleNamespace(
            name=name,
            inputSchema={
                "properties": {
                    argument: {
                        "type": (
                            "boolean"
                            if argument
                            in {"include_metadata", "convert_to_markdown", "include_content"}
                            else "integer"
                            if argument in {"start", "limit"}
                            else "string"
                        )
                    }
                    for argument in arguments
                },
                "required": [],
            },
        )
        for name, arguments in module.TOOL_ARGUMENTS.items()
    ]


@pytest.fixture
def transport(monkeypatch):
    state = SimpleNamespace(
        events=[], tools=tool_schemas(), result=None, failure=None, close_failure=None, calls=[]
    )

    @asynccontextmanager
    async def streams(url, *, http_client):
        assert url == "https://storage.example.test/mcp"
        assert http_client.headers["Authorization"] == "Bearer synthetic-token"
        assert http_client.timeout.connect == 7
        state.events.append("transport-open")
        try:
            yield object(), object(), None
        finally:
            state.events.append("transport-close")
            if state.close_failure is not None:
                raise state.close_failure

    class Session:
        def __init__(self, *args):
            pass

        async def __aenter__(self):
            state.events.append("session-open")
            return self

        async def __aexit__(self, *args):
            state.events.append("session-close")

        async def initialize(self):
            if state.failure:
                raise state.failure

        async def list_tools(self, cursor=None):
            return SimpleNamespace(tools=state.tools, nextCursor=None)

        async def call_tool(self, name, arguments):
            state.calls.append((name, arguments))
            if state.failure:
                raise state.failure
            return state.result

    monkeypatch.setattr(module, "streamable_http_client", streams)
    monkeypatch.setattr(module, "ClientSession", Session)
    return state


def client(**kwargs):
    return module.AtlassianMCPClient(
        "https://storage.example.test/mcp",
        token="synthetic-token",
        timeout_seconds=7,
        **kwargs,
    )


def result(data=None, *, text=None, error=False, modern=False):
    return SimpleNamespace(
        **{
            "structured_content" if modern else "structuredContent": data,
            "is_error" if modern else "isError": error,
        },
        content=[SimpleNamespace(type="text", text=text)] if text is not None else [],
    )


@pytest.mark.parametrize("wrapped", [False, True, "text", "modern"])
async def test_mcp_normalizes_structured_and_json_string_results_and_closes(transport, wrapped):
    payload = {"metadata": {"id": "1"}}
    transport.result = (
        result(text=json.dumps(payload))
        if wrapped == "text"
        else result(
            payload if wrapped == "modern" or not wrapped else {"result": json.dumps(payload)},
            modern=wrapped == "modern",
        )
    )
    connector = client()
    await connector.connect()
    await connector.connect()
    assert await connector.call("confluence_get_page", page_id="1") == payload
    await connector.close()
    await connector.close()
    assert transport.events == [
        "transport-open",
        "session-open",
        "session-close",
        "transport-close",
    ]


@pytest.mark.parametrize("mutation", ["missing", "required", "type"])
async def test_mcp_refuses_incompatible_discovery_and_cleans_up(transport, mutation):
    schema = transport.tools[0].inputSchema
    if mutation == "missing":
        schema["properties"].pop("page_id")
    elif mutation == "required":
        schema["required"] = ["arbitrary_external_argument"]
    else:
        schema["properties"]["page_id"]["type"] = "integer"
    with pytest.raises(StorageUnavailableError, match="could not connect"):
        await client().connect()
    assert transport.events[-2:] == ["session-close", "transport-close"]


async def test_mcp_accepts_nullable_types_and_rejects_non_whitelisted_calls(transport):
    transport.tools[0].inputSchema["properties"]["page_id"] = {"type": ["string", "null"]}
    connector = client()
    await connector.connect()
    for name, arguments in [
        ("confluence_delete_page", {}),
        ("confluence_get_page", {"unsafe": "x"}),
    ]:
        with pytest.raises(StorageUnavailableError):
            await connector.call(name, **arguments)
    assert transport.calls == []
    await connector.close()


@pytest.mark.parametrize(
    "response",
    [
        result({"error": "permission denied"}),
        result({"metadata": {}}, error=True),
        result({"metadata": {}}, error=True, modern=True),
        result(text="not JSON"),
        result(text='"a scalar"'),
        result({"result": "not JSON"}),
    ],
)
async def test_mcp_does_not_turn_errors_or_invalid_payloads_into_success(transport, response):
    connector = client()
    await connector.connect()
    transport.result = response
    with pytest.raises(StorageUnavailableError):
        await connector.call("confluence_get_page", page_id="1")
    await connector.close()


async def test_only_exact_title_absence_is_normalized_as_missing(transport):
    connector = client()
    await connector.connect()
    transport.result = result({"error": "Page with title 'Dossier' not found in space 'BANK'."})
    assert await connector.call("confluence_get_page", title="Dossier", space_key="BANK") is None
    with pytest.raises(StorageUnavailableError):
        await connector.call("confluence_get_page", title="Other", space_key="BANK")
    await connector.close()


async def test_mcp_bounds_results_and_maps_timeouts(transport):
    connector = client(max_result_bytes=32)
    await connector.connect()
    transport.result = result({"content": "x" * 40})
    with pytest.raises(StorageUnavailableError):
        await connector.call("confluence_get_page", page_id="1")
    transport.failure = TimeoutError("synthetic timeout")
    with pytest.raises(StorageUnavailableError):
        await connector.call("confluence_get_page", page_id="1")
    await connector.close()


async def test_mcp_startup_cancellation_preserves_cancellation_and_closes(transport):
    transport.failure = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await client().connect()
    assert transport.events[-2:] == ["session-close", "transport-close"]


@pytest.mark.parametrize("cancelled", [False, True])
async def test_mcp_startup_failure_survives_transport_cleanup_failure(transport, cancelled):
    failure = asyncio.CancelledError() if cancelled else ConnectionError("synthetic refusal")
    transport.failure = failure
    transport.close_failure = ExceptionGroup(
        "transport cleanup", [ConnectionError("synthetic transport failure")]
    )
    connector = client()
    expected = asyncio.CancelledError if cancelled else StorageUnavailableError
    with pytest.raises(expected) as captured:
        await connector.connect()
    if not cancelled:
        assert captured.value.__cause__ is failure
    assert transport.events[-2:] == ["session-close", "transport-close"]
    with pytest.raises(StorageUnavailableError, match="not connected"):
        await connector.call("confluence_get_page", page_id="1")
    await connector.close()


@pytest.mark.parametrize("modern", [False, True])
@pytest.mark.parametrize("repeated", [False, True])
async def test_discovery_follows_sdk_pagination_and_rejects_repeated_cursors(
    transport, monkeypatch, modern, repeated
):
    cursors = []

    async def discover(cursor):
        cursors.append(cursor)
        if modern:
            tools = [
                SimpleNamespace(name=tool.name, input_schema=tool.inputSchema)
                for tool in transport.tools
            ]
        else:
            tools = transport.tools
        return SimpleNamespace(
            tools=tools[:2] if cursor is None else tools[2:],
            **{
                "next_cursor" if modern else "nextCursor": (
                    "continuation" if cursor is None or repeated else None
                )
            },
        )

    if modern:

        async def list_tools(self, *, params=None):
            return await discover(params.cursor if params is not None else None)

    else:

        async def list_tools(self, cursor=None):
            return await discover(cursor)

    monkeypatch.setattr(module.ClientSession, "list_tools", list_tools)
    connector = client()
    if repeated:
        with pytest.raises(StorageUnavailableError):
            await connector.connect()
    else:
        await connector.connect()
        await connector.close()
    assert cursors == [None, "continuation"]
    assert transport.events[-2:] == ["session-close", "transport-close"]
