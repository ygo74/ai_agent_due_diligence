"""Structured study selection for LibreChat's AG-UI input profile v1."""

from collections.abc import AsyncGenerator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any
from uuid import uuid4

from ag_ui.core import (
    BaseEvent,
    Interrupt,
    MessagesSnapshotEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunStartedEvent,
    StateSnapshotEvent,
)
from agent_framework import Agent
from agent_framework_ag_ui import AgentFrameworkAgent

from ...application.service import ReportService
from ...domain.errors import DomainError
from ...domain.execution import current_execution_identity
from ...infrastructure.agent_framework.study_workflow import interactive_study

_PREFIX = "study:"
_TTL = timedelta(minutes=15)
_NEXT = "page:next"
_BACK = "page:back"


def _supports_input(props: Any) -> bool:
    if not isinstance(props, dict) or not isinstance(props.get("librechat"), dict):
        return False
    profile = props["librechat"].get("aguiInput")
    return (
        isinstance(profile, dict)
        and type(profile.get("version")) is int
        and profile["version"] == 1
        and profile.get("jsonSchema") == "draft-07-subset"
        and isinstance(profile.get("widgets"), list)
        and all(widget in profile["widgets"] for widget in ("buttons", "data-table"))
    )


@dataclass(frozen=True)
class _Checkpoint:
    interrupt: Interrupt
    messages: list[dict[str, Any]]
    state: dict[str, Any]
    expires: datetime
    field: str
    choices: tuple[str, ...]
    cursors: tuple[str, ...]
    next_cursor: str

    def answer(self, entry: dict[str, Any]) -> str | None:
        # MAF normalizes a missing cancellation payload to an empty object.
        if entry["status"] == "cancelled" and entry.get("payload", {}) == {}:
            return None
        payload = entry.get("payload")
        if (
            entry["status"] != "resolved"
            or not isinstance(payload, dict)
            or set(payload) != {self.field}
            or payload[self.field] not in self.choices
        ):
            raise ValueError("Invalid study selection.")
        return payload[self.field]


class _Checkpoints:
    """Only the latest prompt for a principal/thread can be consumed, once."""

    def __init__(self) -> None:
        self._pending: dict[tuple[str, str], _Checkpoint] = {}
        self._lock = Lock()

    def save(self, key: tuple[str, str], checkpoint: _Checkpoint) -> None:
        with self._lock:
            now = datetime.now(UTC)
            for stale in [k for k, v in self._pending.items() if v.expires <= now]:
                del self._pending[stale]
            self._pending[key] = checkpoint

    def discard(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._pending.pop(key, None)

    def consume(
        self, key: tuple[str, str], entries: list[dict[str, Any]]
    ) -> tuple[_Checkpoint, str | None]:
        with self._lock:
            pending = self._pending.get(key)
            if (
                pending is None
                or len(entries) != 1
                or entries[0]["interrupt_id"] != pending.interrupt.id
                or pending.expires <= datetime.now(UTC)
            ):
                raise ValueError("Unknown or expired interaction.")
            answer = pending.answer(entries[0])
            del self._pending[key]
            return pending, answer


async def _prompt(
    service: ReportService,
    messages: list[dict[str, Any]],
    state: dict[str, Any],
    cursors: tuple[str, ...],
) -> _Checkpoint:
    rows = []
    next_cursor = ""
    if cursors:
        listing = await service.list_dossiers(limit=50, cursor=cursors[-1])
        for index, dossier in enumerate(listing.dossiers, 1):
            rows.append(
                {
                    "dossierId": dossier["dossier_id"],
                    "label": listing.display_label(dossier, f"Dossier {index}"),
                }
            )
        next_cursor = listing.next_cursor
        if len(cursors) > 1:
            rows.append({"dossierId": _BACK, "label": "← Page précédente"})
        if next_cursor:
            rows.append({"dossierId": _NEXT, "label": "Page suivante →"})

    if rows:
        message = "Sélectionnez le dossier à reprendre."
        field = "dossierId"
        choices = tuple(row[field] for row in rows)
        schema = {"type": "string", "enum": list(choices)}
        ui = {
            "version": 1,
            "widget": "data-table",
            "valueField": field,
            "columns": [{"field": "label", "title": "Étude"}],
            "rows": rows,
        }
    else:
        message = "Nouvelle étude ou étude existante ?"
        field = "action"
        options = [{"const": "new", "title": "Nouvelle étude"}]
        if cursors:
            message = "Aucun dossier disponible. Démarrer une nouvelle étude ?"
        else:
            options.append({"const": "resume", "title": "Reprendre une étude"})
        choices = tuple(option["const"] for option in options)
        schema = {"type": "string", "oneOf": options}
        ui = {"version": 1, "widget": "buttons"}

    expires = datetime.now(UTC) + _TTL
    interrupt = Interrupt(
        id=f"{_PREFIX}{uuid4()}",
        reason="input_required",
        message=message,
        expires_at=expires.isoformat(),
        response_schema={
            "type": "object",
            "properties": {field: schema},
            "required": [field],
            "additionalProperties": False,
        },
        metadata={"ui": ui},
    )
    return _Checkpoint(interrupt, messages, state, expires, field, choices, cursors, next_cursor)


class StudyAGUIAgent(AgentFrameworkAgent):
    def __init__(self, agent: Agent, service: ReportService) -> None:
        super().__init__(agent)
        self._service = service
        self._checkpoints = _Checkpoints()

    async def run(
        self,
        input_data: dict[str, Any],
        *,
        function_invocation_kwargs: Mapping[str, Any] | None = None,
    ) -> AsyncGenerator[BaseEvent, None]:
        entries = input_data.get("resume") or []
        thread = input_data.get("thread_id")
        run_id = input_data.get("run_id") or str(uuid4())
        study_resume = any(entry["interrupt_id"].startswith(_PREFIX) for entry in entries)
        if thread and not entries:
            self._checkpoints.discard((current_execution_identity().hashed_key, thread))
        if not study_resume and (
            entries or not thread or not _supports_input(input_data.get("forwarded_props"))
        ):
            async for event in super().run(
                input_data, function_invocation_kwargs=function_invocation_kwargs
            ):
                yield event
            return

        if not thread:
            yield RunErrorEvent(message="Conversation manquante.", code="INVALID_STUDY_RESUME")
            return
        key = (current_execution_identity().hashed_key, thread)
        messages = input_data.get("messages", [])
        state = input_data.get("state", {})
        cursors: tuple[str, ...] = ()
        if study_resume:
            try:
                previous, answer = self._checkpoints.consume(key, entries)
            except ValueError:
                yield RunErrorEvent(
                    message="Sélection invalide ou expirée.", code="INVALID_STUDY_RESUME"
                )
                return
            messages, state = previous.messages, previous.state
            if answer is None:
                yield RunStartedEvent(thread_id=thread, run_id=run_id)
                yield RunFinishedEvent(thread_id=thread, run_id=run_id)
                return
            if answer in (_NEXT, _BACK):
                cursors = (
                    (*previous.cursors, previous.next_cursor)
                    if answer == _NEXT
                    else previous.cursors[:-1]
                )
                yield RunStartedEvent(thread_id=thread, run_id=run_id)
            else:
                # Only server-validated selections become explicit guard commands.
                command = f"/{answer}" if previous.field == "action" else f"/resume {answer}"
                input_data = dict(
                    input_data,
                    state=state,
                    messages=[*messages, {"role": "user", "id": str(uuid4()), "content": command}],
                )
                input_data.pop("resume")
        if not cursors:
            input_data = dict(input_data, run_id=run_id)
            with interactive_study() as interaction:
                async for event in super().run(
                    input_data, function_invocation_kwargs=function_invocation_kwargs
                ):
                    if isinstance(event, RunErrorEvent):
                        yield event
                        return
                    if not interaction.prompt or isinstance(event, RunStartedEvent):
                        yield event
            if not interaction.prompt:
                return
            cursors = ("",) if interaction.prompt == "dossier" else ()

        try:
            checkpoint = await _prompt(self._service, messages, state, cursors)
        except DomainError:
            yield RunErrorEvent(message="Liste des dossiers indisponible.", code="LIST_FAILED")
            return
        self._checkpoints.save(key, checkpoint)
        yield StateSnapshotEvent(snapshot=state)
        yield MessagesSnapshotEvent(messages=messages)
        yield RunFinishedEvent(
            thread_id=thread,
            run_id=run_id,
            outcome=RunFinishedInterruptOutcome(interrupts=[checkpoint.interrupt]),
        )
