from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from copy import copy
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from agent_framework import (
    AgentResponse,
    AgentResponseUpdate,
    Content,
    FunctionInvocationContext,
    FunctionMiddleware,
    ResponseStream,
)
from pydantic import BaseModel

_TOOL_LABELS = {
    "load_skill": "Chargement des instructions d’un skill",
    "read_skill_resource": "Lecture des ressources d’un skill",
    "initialize_dossier": "Initialisation du dossier",
    "write_report": "Écriture d’un rapport",
    "read_report": "Lecture d’un rapport",
    "list_reports": "Liste des rapports",
    "list_dossiers": "Liste des dossiers autorisés",
    "google_web_search": "Recherche publique",
    "web_fetch": "Consultation d’une source publique",
}

_TOOL_ICONS = {
    "load_skill": "📚",
    "read_skill_resource": "📚",
    "initialize_dossier": "📁",
    "write_report": "📝",
    "read_report": "📖",
    "list_reports": "📁",
    "list_dossiers": "📁",
    "google_web_search": "🔎",
    "web_fetch": "🌐",
}


@dataclass(frozen=True)
class _ProgressStatus:
    text: str


_QueueItem = AgentResponseUpdate | _ProgressStatus | None


def _status(text: str, message_id: str) -> AgentResponseUpdate:
    return AgentResponseUpdate(
        role="assistant",
        message_id=message_id,
        contents=[Content.from_text(f"> {text}\n\n")],
    )


def _safe_string(value: Any, limit: int) -> str | None:
    if not isinstance(value, str) or not value or len(value) > limit:
        return None
    if any(unicodedata.category(char).startswith("C") or char.isspace() for char in value):
        return None
    return value


def _argument(arguments: Any, key: str) -> Any:
    if isinstance(arguments, Mapping):
        return arguments.get(key)
    if isinstance(arguments, BaseModel):
        return getattr(arguments, key, None)
    return None


def _report_path(value: Any) -> str | None:
    path = _safe_string(value, 240)
    if path is None or not re.fullmatch(
        r"(?:raw_findings|deliverables)/(?:[\w.-]+/)*[\w.-]+\.md", path
    ):
        return None
    if any(part in {".", ".."} for part in path.split("/")):
        return None
    return path


def _public_host(value: Any) -> str | None:
    url = _safe_string(value, 2048)
    if url is None:
        return None
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        host = (parsed.hostname or "").removesuffix(".").encode("idna").decode("ascii").lower()
        if not host or len(host) > 253 or parsed.port == 0:
            return None
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            labels = host.split(".")
            if len(labels) < 2 or host.endswith((".localhost", ".local", ".internal")):
                return None
            if not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels
            ):
                return None
        else:
            if not address.is_global:
                return None
        return host
    except ValueError:
        return None


def _tool_context(name: str, arguments: Any, skill_names: frozenset[str]) -> str | None:
    if name in {"read_report", "write_report"}:
        return _report_path(_argument(arguments, "relative_path"))
    if name == "web_fetch":
        return _public_host(_argument(arguments, "url"))
    if name in {"load_skill", "read_skill_resource"}:
        skill = _safe_string(_argument(arguments, "skill_name"), 100)
        if (
            skill is not None
            and skill in skill_names
            and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill)
        ):
            return skill
    return None


def _has_error(result: Any) -> bool:
    if isinstance(result, Content):
        if result.type == "error" or result.exception is not None:
            return True
        if result.type == "text":
            return _has_error(result.text)
    if isinstance(result, str) and len(result) <= 4096 and result.lstrip().startswith("{"):
        with suppress(ValueError, RecursionError):
            return _has_error(json.loads(result))
    if isinstance(result, list):
        return any(_has_error(item) for item in result)
    if isinstance(result, dict):
        return result.get("is_error") is True
    return False


class _ProgressMiddleware(FunctionMiddleware):
    def __init__(
        self, queue: asyncio.Queue[_QueueItem], *, skill_names: frozenset[str] = frozenset()
    ) -> None:
        self.queue = queue
        self.skill_names = frozenset(skill_names)
        self.counter = 0

    async def process(
        self,
        context: FunctionInvocationContext,
        call_next: Callable[[], Awaitable[None]],
    ) -> None:
        self.counter += 1
        name = context.function.name
        label = _TOOL_LABELS.get(name, "Appel d’un outil")
        detail = _tool_context(name, context.arguments, self.skill_names)
        if detail is not None:
            label = f"{label} — `{detail}`"
        icon = _TOOL_ICONS.get(name, "⚙️")
        label = f"{icon} Étape {self.counter} — {label}"
        await self.queue.put(_ProgressStatus(f"{label} : en cours."))
        # Let the consumer send the start status before a synchronous tool executes.
        await asyncio.sleep(0)
        try:
            await call_next()
        except asyncio.CancelledError:
            raise
        except Exception:
            await self.queue.put(_ProgressStatus(f"{label} : échec."))
            raise
        else:
            state = "échec" if _has_error(context.result) else "appel terminé"
            await self.queue.put(_ProgressStatus(f"{label} : {state}."))


def with_progress(
    start_run: Callable[
        [FunctionMiddleware], ResponseStream[AgentResponseUpdate, AgentResponse[Any]]
    ],
    *,
    skill_names: frozenset[str] = frozenset(),
) -> ResponseStream[AgentResponseUpdate, AgentResponse[Any]]:
    """Decorate only the client-facing stream, never the agent's session messages."""
    queue: asyncio.Queue[_QueueItem] = asyncio.Queue(maxsize=32)
    middleware = _ProgressMiddleware(queue, skill_names=skill_names)
    source: ResponseStream[AgentResponseUpdate, AgentResponse[Any]] | None = None
    failed = False

    async def produce() -> None:
        nonlocal source, failed
        try:
            source = start_run(middleware)
            async with source:
                async for update in source:
                    await queue.put(update)
                # Surface finalizer failures through the same failed-stream path.
                await source.get_final_response()
        except Exception as exc:
            failed = True
            logging.getLogger(__name__).error(
                "Agent stream failed (error_type=%s).", type(exc).__name__
            )
            await queue.put(_ProgressStatus("⚠️ Le traitement a rencontré une erreur."))
        await queue.put(None)

    async def updates():
        progress_id: str | None = f"msg_{uuid4().hex}"
        source_id: str | None = None
        yield _status("⏳ Traitement de la demande démarré.", progress_id)
        producer = asyncio.create_task(produce())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                if isinstance(item, _ProgressStatus):
                    progress_id = progress_id or f"msg_{uuid4().hex}"
                    source_id = None
                    yield _status(item.text, progress_id)
                else:
                    # Never reopen a progress item after a native update has closed it.
                    progress_id = None
                    source_id = item.message_id or source_id or f"msg_{uuid4().hex}"
                    projected = copy(item)
                    projected.message_id = source_id
                    yield projected
        finally:
            producer.cancel()
            with suppress(asyncio.CancelledError):
                await producer

    async def finalize(updates: Sequence[AgentResponseUpdate]) -> AgentResponse[Any]:
        projected = AgentResponse.from_updates(updates)
        if failed:
            # Keep partial message boundaries in the native failed Responses projection.
            projected.raw_representation = {
                "status": "failed",
                "error": {
                    "code": "server_error",
                    "message": "Le traitement a rencontré une erreur.",
                },
            }
            return projected
        assert source is not None
        final = copy(await source.get_final_response())
        # Preserve final metadata/status, but project the same messages as the SSE deltas.
        final.messages = projected.messages
        return final

    return ResponseStream(updates(), finalizer=finalize)
