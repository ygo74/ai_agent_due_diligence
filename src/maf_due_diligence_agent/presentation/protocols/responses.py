from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Annotated, Any, cast

from agent_framework import Agent, AgentSession
from agent_framework_hosting import AgentState
from agent_framework_hosting_responses import (
    create_response_id,
    responses_from_run,
    responses_from_streaming_run,
    responses_session_id,
    responses_to_run,
)
from anyio import CancelScope
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from ...infrastructure.agent_framework.progress import with_progress
from ...infrastructure.security.oauth import Principal
from ..http.security import require_principal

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


class _ClosingStreamingResponse(StreamingResponse):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # A failed ASGI send can leave the body generator suspended at yield.
            with CancelScope(shield=True):
                close = getattr(self.body_iterator, "aclose", None)
                if close is not None:
                    await close()


def responses_router(
    agent: Agent,
    state: AgentState[Agent],
    *,
    progress_enabled: bool = True,
    progress_skill_names: frozenset[str] = frozenset(),
) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["OpenAI Responses"])

    @router.post("/responses")
    async def create_response(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(require_principal)],
    ) -> Any:
        if body.get("instructions") or (
            isinstance(body.get("input"), list)
            and any(
                isinstance(item, dict) and item.get("role") in {"system", "developer"}
                for item in body["input"]
            )
        ):
            raise HTTPException(
                status_code=422, detail="Agent instructions are configured server-side."
            )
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
        session_key = _session_key(principal.authorization_key, requested_session or response_id)
        session = await state.get_or_create_session(session_key)

        if run["stream"]:
            stream = (
                with_progress(
                    lambda observer: agent.run(
                        run["messages"],
                        options=options,
                        session=session,
                        stream=True,
                        middleware=[observer],
                    ),
                    skill_names=progress_skill_names,
                )
                if progress_enabled
                else agent.run(run["messages"], options=options, session=session, stream=True)
            )

            async def events() -> AsyncIterator[str]:
                async with stream:
                    async for event in responses_from_streaming_run(
                        stream,
                        response_id=response_id,
                        conversation_id=conversation_id,
                    ):
                        yield event
                await _persist_response_session(
                    state,
                    session,
                    principal.authorization_key,
                    response_id,
                    requested_session,
                    is_conversation,
                )

            return _ClosingStreamingResponse(
                events(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        result = await agent.run(run["messages"], options=options, session=session, stream=False)
        await _persist_response_session(
            state,
            session,
            principal.authorization_key,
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
