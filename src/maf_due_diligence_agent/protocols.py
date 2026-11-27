from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Annotated, Any, cast

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentInterface, AgentSkill
from agent_framework import Agent, AgentSession
from agent_framework.a2a import A2AExecutor
from agent_framework_hosting import AgentState
from agent_framework_hosting_a2a import AgentA2AAdapter
from agent_framework_hosting_responses import (
    create_response_id,
    responses_from_run,
    responses_from_streaming_run,
    responses_session_id,
    responses_to_run,
)
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from starlette.applications import Starlette

from .config import Settings
from .security import Principal, require_principal

_ALLOWED_RESPONSE_OPTIONS = frozenset(
    {
        "frequency_penalty",
        "max_tokens",
        "presence_penalty",
        "seed",
        "stop",
        "temperature",
        "top_p",
    }
)


def responses_router(agent: Agent, state: AgentState[Agent]) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["OpenAI Responses"])

    @router.post("/responses")
    async def create_response(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(require_principal)],
    ) -> Any:
        try:
            run = responses_to_run(body)
            requested_session, is_conversation = responses_session_id(body)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        options = {
            key: value
            for key, value in cast("Mapping[str, Any]", run["options"]).items()
            if key in _ALLOWED_RESPONSE_OPTIONS
        }
        response_id = create_response_id()
        conversation_id = requested_session if is_conversation else None
        session_key = _session_key(principal.subject, requested_session or response_id)
        session = await state.get_or_create_session(session_key)

        if run["stream"]:
            stream = agent.run(run["messages"], options=options, session=session, stream=True)

            async def events() -> AsyncIterator[str]:
                async for event in responses_from_streaming_run(
                    stream,
                    response_id=response_id,
                    conversation_id=conversation_id,
                ):
                    yield event
                await _persist_response_session(
                    state,
                    session,
                    principal.subject,
                    response_id,
                    requested_session,
                    is_conversation,
                )

            return StreamingResponse(
                events(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        result = await agent.run(run["messages"], options=options, session=session, stream=False)
        await _persist_response_session(
            state,
            session,
            principal.subject,
            response_id,
            requested_session,
            is_conversation,
        )
        return responses_from_run(
            result,
            response_id=response_id,
            conversation_id=conversation_id,
        )

    return router


async def _persist_response_session(
    state: AgentState[Agent],
    session: AgentSession,
    subject: str,
    response_id: str,
    requested_session: str | None,
    is_conversation: bool | None,
) -> None:
    key = requested_session if is_conversation else response_id
    await state.set_session(_session_key(subject, key), session)


def _session_key(subject: str, protocol_id: str) -> str:
    return f"oauth:{subject}:{protocol_id}"


async def create_a2a_application(agent: Agent, settings: Settings) -> Starlette:
    interface = AgentInterface(
        url=f"{settings.public_base_url.rstrip('/')}/a2a/",
        protocol_binding="JSONRPC",
        protocol_version="1.0",
    )
    skill = AgentSkill(
        id="agent-invocation",
        name="Agent invocation",
        description="Processes text tasks with the configured agent.",
        tags=["agent"],
        examples=[],
        input_modes=["text"],
        output_modes=["text"],
    )
    adapter = AgentA2AAdapter(
        agent,
        version=settings.app_version,
        supported_interfaces=[interface],
        skills=[skill],
        capabilities=AgentCapabilities(streaming=True),
        infer_skills=False,
    )
    card = await adapter.get_card()
    request_handler = DefaultRequestHandler(
        agent_executor=A2AExecutor(agent, stream=True),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    return Starlette(
        routes=[
            *create_agent_card_routes(card),
            *create_jsonrpc_routes(request_handler, "/"),
        ]
    )
