from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentInterface, AgentSkill
from agent_framework import Agent
from agent_framework.a2a import A2AExecutor
from agent_framework_hosting_a2a import AgentA2AAdapter
from starlette.applications import Starlette

from ...infrastructure.config.settings import Settings


async def create_a2a_application(
    agent: Agent, settings: Settings, skill_metadata: Sequence[dict[str, Any]] = ()
) -> Starlette:
    interface = AgentInterface(
        url=f"{settings.public_base_url.rstrip('/')}/a2a/",
        protocol_binding="JSONRPC",
        protocol_version="1.0",
    )
    skills = [
        AgentSkill(
            id=item["name"],
            name=item["name"],
            description=item["description"],
            tags=["due-diligence"],
            input_modes=["text"],
            output_modes=["text"],
        )
        for item in skill_metadata
    ]
    if not skills:
        skills = [
            AgentSkill(
                id="agent-invocation",
                name="Agent invocation",
                description="Processes text tasks with the configured agent.",
                tags=["agent"],
                input_modes=["text"],
                output_modes=["text"],
            )
        ]
    adapter = AgentA2AAdapter(
        agent,
        version=settings.app_version,
        supported_interfaces=[interface],
        skills=skills,
        capabilities=AgentCapabilities(streaming=True),
        infer_skills=False,
    )
    card = await adapter.get_card()
    handler = DefaultRequestHandler(
        agent_executor=A2AExecutor(agent, stream=True),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    return Starlette(
        routes=[
            *create_agent_card_routes(card),
            *create_jsonrpc_routes(handler, "/"),
        ]
    )
