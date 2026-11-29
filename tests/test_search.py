import asyncio

import pytest
from agent_framework import Content, FunctionTool

from maf_due_diligence_agent.config import Settings
from maf_due_diligence_agent.infrastructure.search import mcp


class FakeConnector:
    instances = []

    def __init__(self, **kwargs):
        self.options = kwargs
        self.closed = False
        self.calls = []
        self.functions = [
            FunctionTool(
                name=name,
                input_model={
                    "type": "object",
                    "properties": {arg: {"type": "string"}},
                    "required": [arg],
                },
            )
            for name, arg in [("search", "query"), ("fetch", "url")]
        ]
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def call_tool(self, name, **kwargs):
        self.calls.append((name, kwargs))
        return "public source"


@pytest.mark.asyncio
async def test_search_allowlist_service_auth_and_cleanup(monkeypatch):
    monkeypatch.setattr(mcp, "MCPStreamableHTTPTool", FakeConnector)
    settings = Settings(
        research_mcp_url="https://research.example.test/mcp",
        research_mcp_token="service-test-token",
        foundry_api_key="model-test-key",
    )
    gateway = mcp.PublicResearchGateway(settings)
    await gateway.connect()
    connector = FakeConnector.instances[-1]
    search, fetch = gateway.tools()
    assert await search("public startup funding") == "public source"
    assert await fetch("https://example.com/report") == "public source"
    assert connector.options["allowed_tools"] == {"search", "fetch"}
    assert connector.options["load_prompts"] is False
    assert connector.options["static_headers"] == {"Authorization": "Bearer service-test-token"}
    assert connector.calls == [
        ("search", {"query": "public startup funding"}),
        ("fetch", {"url": "https://example.com/report"}),
    ]
    await gateway.close()
    assert connector.closed


@pytest.mark.asyncio
async def test_unavailable_and_private_fetch_rejected():
    gateway = mcp.PublicResearchGateway(Settings())
    await gateway.connect()
    search, fetch = gateway.tools()
    assert "unavailable" in await search("public information")
    for url in (
        "file:///etc/passwd",
        "http://127.0.0.1/",
        "http://localhost/",
        "https://10.0.0.1/",
        "https://user:pass@example.com/",
    ):
        with pytest.raises(ValueError):
            await fetch(url)
    with pytest.raises(ValueError):
        await search("")


@pytest.mark.asyncio
@pytest.mark.parametrize("text_blocks", [[], ["first", "second"]])
async def test_native_research_content_is_readable(monkeypatch, text_blocks):
    monkeypatch.setattr(mcp, "MCPStreamableHTTPTool", FakeConnector)
    gateway = mcp.PublicResearchGateway(
        Settings(research_mcp_url="https://research.example.test/mcp")
    )
    await gateway.connect()

    async def content_call(*args, **kwargs):
        return [Content.from_text(text) for text in text_blocks]

    gateway._connector.call_tool = content_call
    try:
        search, _ = gateway.tools()
        result = await search("public data")
        assert result == (
            "\n".join(text_blocks) if text_blocks else "Research service returned no readable text."
        )
    finally:
        await gateway.close()


@pytest.mark.asyncio
async def test_discovery_failure_closes_connector(monkeypatch):
    class MissingConnector(FakeConnector):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.functions = []

    monkeypatch.setattr(mcp, "MCPStreamableHTTPTool", MissingConnector)
    gateway = mcp.PublicResearchGateway(Settings(research_mcp_url="https://research.example.test"))
    with pytest.raises(ValueError, match="not discovered"):
        await gateway.connect()
    assert MissingConnector.instances[-1].closed


@pytest.mark.asyncio
async def test_fetch_supports_remote_array_of_urls(monkeypatch):
    class ArrayFetchConnector(FakeConnector):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.functions[1] = FunctionTool(
                name="fetch",
                input_model={
                    "type": "object",
                    "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
                    "required": ["urls"],
                },
            )

    monkeypatch.setattr(mcp, "MCPStreamableHTTPTool", ArrayFetchConnector)
    gateway = mcp.PublicResearchGateway(
        Settings(
            research_mcp_url="https://research.example.test/mcp",
            research_search_tool="search",
            research_fetch_tool="fetch",
            research_url_argument="urls",
        )
    )
    await gateway.connect()
    try:
        _, fetch = gateway.tools()
        assert await fetch("https://example.com/report") == "public source"
        assert ArrayFetchConnector.instances[-1].calls == [
            ("fetch", {"urls": ["https://example.com/report"]})
        ]
    finally:
        await gateway.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_type, required", [("integer", ["query"]), ("string", ["query", "secret"])]
)
async def test_invalid_remote_schema_closes_connection(monkeypatch, invalid_type, required):
    class InvalidConnector(FakeConnector):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.functions[0] = FunctionTool(
                name="search",
                input_model={
                    "type": "object",
                    "properties": {"query": {"type": invalid_type}},
                    "required": required,
                },
            )

    monkeypatch.setattr(mcp, "MCPStreamableHTTPTool", InvalidConnector)
    gateway = mcp.PublicResearchGateway(Settings(research_mcp_url="https://research.example.test"))
    with pytest.raises(ValueError, match="argument"):
        await gateway.connect()
    assert InvalidConnector.instances[-1].closed


@pytest.mark.asyncio
async def test_timeout_and_truncation(monkeypatch):
    monkeypatch.setattr(mcp, "MCPStreamableHTTPTool", FakeConnector)
    gateway = mcp.PublicResearchGateway(
        Settings(research_mcp_url="http://localhost:8888/mcp", research_max_result_chars=6)
    )
    await gateway.connect()
    search, _ = gateway.tools()
    assert "truncated" in await search("public")

    async def slow_call(*args, **kwargs):
        await asyncio.sleep(5)

    gateway._connector.call_tool = slow_call
    gateway.settings.research_timeout_seconds = 0.01
    with pytest.raises(TimeoutError):
        await search("public")
    await gateway.close()


@pytest.mark.asyncio
async def test_real_mcp_transport_discovery_and_service_token():
    import socket
    import threading
    import time

    import uvicorn
    from mcp.server import MCPServer

    server = MCPServer("public-research-test")

    @server.tool()
    def lookup(topic: str) -> str:
        return f"Public source: {topic}"

    @server.tool()
    def retrieve(address: str) -> str:
        return f"Public page: {address}"

    @server.tool()
    def unused_tool() -> str:
        return "not exposed"

    app = server.streamable_http_app(stateless_http=True)
    received_auth = []

    class RecordServiceAuth:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] == "http":
                received_auth.append(dict(scope["headers"]).get(b"authorization"))
            await self.app(scope, receive, send)

    app.add_middleware(RecordServiceAuth)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    runtime = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=runtime.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    gateway = mcp.PublicResearchGateway(
        Settings(
            research_mcp_url=f"http://127.0.0.1:{port}/mcp",
            research_mcp_token="service-test-only",
            research_search_tool="lookup",
            research_fetch_tool="retrieve",
            research_query_argument="topic",
            research_url_argument="address",
        )
    )
    try:
        deadline = time.monotonic() + 10
        while not runtime.started and thread.is_alive() and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        assert runtime.started
        await gateway.connect()
        assert {function.name for function in gateway._connector.functions} == {
            "lookup",
            "retrieve",
        }
        search, fetch = gateway.tools()
        assert "Public source: public startup" in await search("public startup")
        assert "Public page" in await fetch("https://example.com/public")
        assert received_auth and set(received_auth) == {b"Bearer service-test-only"}
    finally:
        await gateway.close()
        runtime.should_exit = True
        await asyncio.to_thread(thread.join, 10)
        sock.close()
    assert not thread.is_alive()
