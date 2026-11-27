from __future__ import annotations

from agent_framework import Agent
from agent_framework_hosting_mcp import AgentMCPTool
from mcp.server import MCPServer
from mcp.types import CallToolResult


def create_mcp_application(agent: Agent):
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

    return server.streamable_http_app(streamable_http_path="/", stateless_http=True)
