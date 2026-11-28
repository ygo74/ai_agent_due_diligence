from __future__ import annotations

from urllib.parse import urlsplit

from agent_framework import Agent
from agent_framework_hosting_mcp import AgentMCPTool
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult


def create_mcp_application(agent: Agent, public_base_url: str = "http://localhost:8000"):
    adapter = AgentMCPTool(agent, name="invoke_agent", argument_name="task")
    server = MCPServer(
        name="maf-agent",
        version="0.1.0",
        instructions="Invoke the agent with a task in natural language.",
    )

    @server.tool(name="invoke_agent", description=agent.description or "Invoke the agent")
    async def invoke_agent(task: str) -> CallToolResult:
        result = await adapter.call_tool(
            name="invoke_agent",
            arguments={"task": task},
        )
        return result

    public = urlsplit(public_base_url)
    security = TransportSecuritySettings(
        allowed_hosts=[public.netloc, "localhost:*", "127.0.0.1:*", "[::1]:*"],
        allowed_origins=[
            f"{public.scheme}://{public.netloc}",
            "http://localhost:*",
            "http://127.0.0.1:*",
        ],
    )
    return server.streamable_http_app(
        streamable_http_path="/", stateless_http=True, transport_security=security
    )
