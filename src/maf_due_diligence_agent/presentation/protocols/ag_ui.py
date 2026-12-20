"""Structured study selection for AG-UI frontend tools and legacy interrupts."""

import asyncio
import json
from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing, suppress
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
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from agent_framework import Agent
from agent_framework_ag_ui import AgentFrameworkAgent

from ...application.service import ReportService
from ...domain.errors import DomainError
from ...domain.execution import current_execution_identity
from ...infrastructure.agent_framework.report_progress import (
    ReportProgress,
    observe_reports,
    report_operation,
)
from ...infrastructure.agent_framework.study_workflow import interactive_study
from .frontend_tools import ASK, RENDER, FrontendTools, checked_events

_PREFIX = "study:"
_TTL = timedelta(minutes=15)
_NEXT = "page:next"
_BACK = "page:back"
_FORM = "study_form_"
_CANCEL = "cancel"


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
    labels: tuple[str, ...] = ()

    def answer(self, entry: dict[str, Any]) -> str | None:
        if self.labels:
            result = json.loads(entry.get("content") or "null")
            if not isinstance(result, dict):
                raise ValueError("Missing study answer.")
            if result.get("status") in ("declined", "skipped"):
                return None
            if result.get("status") != "answered":
                raise ValueError("Invalid study status.")
            answers = result.get("answers")
            if not isinstance(answers, dict) or set(answers) != {self.field}:
                raise ValueError("Invalid study answer.")
            answer = answers[self.field]
            if (
                not isinstance(answer, dict)
                or set(answer) != {"selected"}
                or not isinstance(answer["selected"], list)
                or len(answer["selected"]) != 1
                or answer["selected"][0] not in self.labels
            ):
                raise ValueError("Invalid study selection.")
            choice = self.choices[self.labels.index(answer["selected"][0])]
            return None if choice == _CANCEL else choice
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
    frontend: FrontendTools,
) -> _Checkpoint:
    form = ASK in frontend.names
    english = form and frontend.locale.lower().split("-")[0] == "en"
    rows = []
    next_cursor = ""
    if cursors:
        limit, cursor = 4 if form else 50, cursors[-1]
        listing = await report_operation(
            "list_dossiers",
            {"limit": limit, "cursor": cursor},
            lambda: service.list_dossiers(limit=limit, cursor=cursor),
            lambda result: result.as_dict(),
        )
        for index, dossier in enumerate(listing.dossiers, 1):
            rows.append(
                {
                    "dossierId": dossier["dossier_id"],
                    "label": listing.display_label(dossier, f"Dossier {index}"),
                }
            )
        next_cursor = listing.next_cursor
        if len(cursors) > 1:
            rows.append(
                {"dossierId": _BACK, "label": "Previous" if english else "← Page précédente"}
            )
        if next_cursor:
            rows.append({"dossierId": _NEXT, "label": "Next" if english else "Page suivante →"})

    if rows:
        message = "Select a study to resume." if english else "Sélectionnez le dossier à reprendre."
        field = "dossierId"
        choices = tuple(row[field] for row in rows)
        labels = tuple(f"{index}. {row['label']}" for index, row in enumerate(rows, 1))
        schema = {"type": "string", "enum": list(choices)}
        ui = {
            "version": 1,
            "widget": "data-table",
            "valueField": field,
            "columns": [{"field": "label", "title": "Étude"}],
            "rows": rows,
        }
    else:
        message = "New or existing study?" if english else "Nouvelle étude ou étude existante ?"
        field = "action"
        options = [{"const": "new", "title": "New study" if english else "Nouvelle étude"}]
        if cursors:
            message = (
                "No studies available. Start a new study?"
                if english
                else "Aucun dossier disponible. Démarrer une nouvelle étude ?"
            )
        else:
            options.append(
                {"const": "resume", "title": "Resume a study" if english else "Reprendre une étude"}
            )
        choices = tuple(option["const"] for option in options)
        labels = tuple(option["title"] for option in options)
        schema = {"type": "string", "oneOf": options}
        ui = {"version": 1, "widget": "buttons"}

    if form and len(choices) == 1:
        choices += (_CANCEL,)
        labels += ("Cancel" if english else "Annuler",)
    expires = datetime.now(UTC) + _TTL
    interrupt = Interrupt(
        id=f"{_FORM if form else _PREFIX}{uuid4()}",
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
    return _Checkpoint(
        interrupt,
        messages,
        state,
        expires,
        field,
        choices,
        cursors,
        next_cursor,
        labels if form else (),
    )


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
        thread = input_data.get("thread_id")
        run_id = input_data.get("run_id") or str(uuid4())
        queue: asyncio.Queue[BaseEvent | None] = asyncio.Queue(maxsize=64)

        async def observe(progress: ReportProgress) -> None:
            if progress.result is None:
                await queue.put(
                    ToolCallStartEvent(
                        tool_call_id=progress.call_id,
                        tool_call_name=progress.name,
                    )
                )
                await queue.put(
                    ToolCallArgsEvent(
                        tool_call_id=progress.call_id,
                        delta=json.dumps(dict(progress.arguments)),
                    )
                )
                await queue.put(ToolCallEndEvent(tool_call_id=progress.call_id))
            else:
                await queue.put(
                    ToolCallResultEvent(
                        tool_call_id=progress.call_id,
                        message_id=str(uuid4()),
                        content=json.dumps(dict(progress.result)),
                    )
                )

        async def produce() -> None:
            with observe_reports(observe):
                source = self._run(
                    dict(input_data, run_id=run_id),
                    function_invocation_kwargs=function_invocation_kwargs,
                )
                try:
                    async with aclosing(source):
                        async for event in source:
                            if not isinstance(event, RunStartedEvent):
                                await queue.put(event)
                except Exception:
                    await queue.put(
                        RunErrorEvent(
                            message="Agent run failed.",
                            code="AGENT_RUN_FAILED",
                        )
                    )
                await queue.put(None)

        if not thread:
            yield RunErrorEvent(message="Conversation manquante.", code="INVALID_STUDY_RESUME")
            return
        task = asyncio.create_task(produce())
        try:
            yield RunStartedEvent(thread_id=thread, run_id=run_id)
            while (event := await queue.get()) is not None:
                yield event
                if isinstance(event, RunErrorEvent):
                    return
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def _run(
        self,
        input_data: dict[str, Any],
        *,
        function_invocation_kwargs: Mapping[str, Any] | None = None,
    ) -> AsyncGenerator[BaseEvent, None]:
        frontend = FrontendTools.negotiate(input_data)
        input_data = dict(
            input_data,
            tools=[
                tool
                for tool in input_data.get("tools", [])
                if tool["name"] not in (ASK, RENDER) or tool["name"] in frontend.names
            ],
        )
        messages = input_data.get("messages", [])
        last = messages[-1] if messages else {}
        tool_reply = last.get("role") == "tool"
        entries = input_data.get("resume") or []
        call_id = last.get("toolCallId") or last.get("tool_call_id", "")
        if tool_reply and call_id.startswith(_FORM):
            if entries or ASK not in frontend.names:
                yield RunErrorEvent(message="Invalid UI contract.", code="INVALID_STUDY_RESUME")
                return
            entries = [{"interrupt_id": call_id, "content": last.get("content")}]
        thread = input_data.get("thread_id")
        run_id = input_data.get("run_id") or str(uuid4())
        study_resume = any(entry["interrupt_id"].startswith((_PREFIX, _FORM)) for entry in entries)
        if thread and not entries:
            self._checkpoints.discard((current_execution_identity().hashed_key, thread))
        interactive = ASK in frontend.names or _supports_input(input_data.get("forwarded_props"))
        instructions = frontend.instructions()
        if not study_resume and (entries or not thread or (not interactive and not instructions)):
            with interactive_study(prompt_enabled=False):
                source = super().run(
                    input_data, function_invocation_kwargs=function_invocation_kwargs
                )
                async with aclosing(source):
                    async for event in source:
                        yield event
            return

        if not thread:
            yield RunErrorEvent(message="Conversation manquante.", code="INVALID_STUDY_RESUME")
            return
        key = (current_execution_identity().hashed_key, thread)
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
                input_data.pop("resume", None)
                tool_reply = False
        if not cursors:
            input_data = dict(input_data, run_id=run_id)
            with interactive_study(
                instructions=instructions,
                frontend_answer=tool_reply,
                prompt_enabled=interactive,
            ) as interaction:
                source = super().run(
                    input_data, function_invocation_kwargs=function_invocation_kwargs
                )
                async with aclosing(source):
                    events = checked_events(source) if frontend.names else source
                    async for event in events:
                        if isinstance(event, RunErrorEvent):
                            yield event
                            return
                        if not interaction.prompt or isinstance(event, RunStartedEvent):
                            yield event
            if not interaction.prompt:
                return
            cursors = ("",) if interaction.prompt == "dossier" else ()

        try:
            checkpoint = await _prompt(self._service, messages, state, cursors, frontend)
        except DomainError:
            yield RunErrorEvent(message="Liste des dossiers indisponible.", code="LIST_FAILED")
            return
        self._checkpoints.save(key, checkpoint)
        if checkpoint.labels:
            call_id = checkpoint.interrupt.id
            question = {
                "id": checkpoint.field,
                "question": checkpoint.interrupt.message,
                "type": "single_select",
                "required": True,
                "options": [{"label": label} for label in checkpoint.labels],
            }
            yield ToolCallStartEvent(tool_call_id=call_id, tool_call_name=ASK)
            yield ToolCallArgsEvent(
                tool_call_id=call_id, delta=json.dumps({"questions": [question]})
            )
            yield ToolCallEndEvent(tool_call_id=call_id)
            yield RunFinishedEvent(thread_id=thread, run_id=run_id)
            return
        yield StateSnapshotEvent(snapshot=state)
        yield MessagesSnapshotEvent(messages=messages)
        yield RunFinishedEvent(
            thread_id=thread,
            run_id=run_id,
            outcome=RunFinishedInterruptOutcome(interrupts=[checkpoint.interrupt]),
        )
