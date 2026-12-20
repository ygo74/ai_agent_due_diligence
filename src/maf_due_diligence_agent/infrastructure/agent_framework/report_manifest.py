from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from copy import copy
from typing import Any
from uuid import uuid4

from agent_framework import (
    AgentContext,
    AgentMiddleware,
    AgentResponse,
    AgentResponseUpdate,
    Content,
    Message,
    MiddlewareFailure,
    ResponseStream,
)

from ...application.service import ReportService
from ..storage.report_urls import validate_page_url
from .study_workflow import require_workflow

_manifest: ContextVar[dict[tuple[str, str], dict[str, Any]] | None] = ContextVar(
    "report_manifest", default=None
)
_LABELS = {
    "synthese-executive": "Synthèse exécutive",
    "diligence-report": "Rapport préliminaire de due diligence",
    "risk-register": "Registre des risques",
    "remediation-plan": "Plan de diligence et remédiation proposé",
    "review-handoff": "Handoff et revue humaine",
    "intake": "Intake",
    "evidence-register": "Registre d’évidence",
    "applicability": "Applicabilité",
    "architecture-review": "Revue architecture",
}


def record_reports(dossier_id: str, reports: Sequence[dict[str, Any]]) -> None:
    manifest = _manifest.get()
    if manifest is not None:
        for report in reports:
            manifest[(dossier_id, report["relative_path"])] = dict(report)


def manifest_section(manifest: dict[tuple[str, str], dict[str, Any]]) -> str:
    if not manifest:
        return ""
    lines = ["### Rapports enregistrés", ""]
    for (_, path), report in sorted(manifest.items()):
        stem = path.rsplit("/", 1)[-1].removesuffix(".md")
        label = _LABELS.get(stem, stem.replace("-", " ").replace("_", " ").capitalize())
        label = re.sub(r"([\\\[\]])", r"\\\1", label)
        try:
            url = validate_page_url(report.get("url", ""))
        except (TypeError, ValueError):
            url = ""
        lines.append(f"- [{label}](<{url}>)" if url else f"- {label} — lien indisponible.")
    return "\n".join(lines)


def _conclusion(text: str, section: str) -> str:
    # The model's saved-report section is replaced, not used as a source of URLs.
    text = re.sub(
        r"(?ims)^#{1,6}[ \t]+(?:\*\*)?Rapports enregistrés(?:\*\*)?[ \t]*[:：]?[ \t]*"
        r"(?:\n|\Z).*?(?=^#{1,6}[ \t]+|\Z)",
        "",
        text,
    )
    return f"{text.rstrip()}\n\n{section}" if section else text.rstrip()


def _collect_conclusion(item: Message | AgentResponseUpdate, text: list[str]) -> list[Content]:
    remaining = []
    for content in item.contents:
        # A tool result starts a new model turn, not a continuation of the draft.
        if content.type == "function_result":
            text.clear()
        if content.type == "text" and item.role == "assistant":
            text.append(content.text)
        else:
            remaining.append(content)
    return remaining


def _without_rendered_text(text: str, response: AgentResponse) -> str:
    for message in reversed(response.messages):
        for content in reversed(message.contents):
            if content.type == "function_result":
                return text
            if content.type != "function_call" or content.name != "render_output":
                continue
            blocks = (content.parse_arguments() or {}).get("blocks")
            if not isinstance(blocks, list):
                continue
            for block in blocks:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "markdown"
                    and isinstance(block.get("text"), str)
                    and block["text"].strip() == text.strip()
                ):
                    return ""
    return text


def _final(response: AgentResponse, section: str) -> AgentResponse:
    result = copy(response)
    messages = []
    assistant_text: list[str] = []
    for original in response.messages:
        message = copy(original)
        message.contents = _collect_conclusion(original, assistant_text)
        if message.contents:
            messages.append(message)
    conclusion = _conclusion(_without_rendered_text("\n".join(assistant_text), response), section)
    if not section and conclusion == response.text.rstrip():
        return response
    if conclusion:
        messages.append(Message("assistant", [conclusion]))
    result.messages = messages
    return result


class ReportManifestMiddleware(AgentMiddleware):
    def __init__(self, report_service: ReportService | None = None) -> None:
        self._report_service = report_service

    async def _complete(self, manifest: dict[tuple[str, str], dict[str, Any]]) -> None:
        if self._report_service is None:
            return
        scope = require_workflow(require_study_choice=False)
        dossier_ids = {dossier for dossier, _path in manifest}
        if scope is not None:
            active = scope.guard.active_dossier(scope.session_key)
            if active:
                dossier_ids.add(active)
        for dossier in dossier_ids:
            try:
                listing = (await self._report_service.list_reports(dossier)).as_dict()
            except Exception as exc:
                raise MiddlewareFailure("The saved-report listing could not be verified.") from exc
            for key in list(manifest):
                if key[0] == dossier:
                    del manifest[key]
            for report in listing["reports"]:
                manifest[(dossier, report["relative_path"])] = report

    async def process(
        self, context: AgentContext, call_next: Callable[[], Awaitable[None]]
    ) -> None:
        manifest: dict[tuple[str, str], dict[str, Any]] = {}
        token = _manifest.set(manifest)
        try:
            await call_next()
        finally:
            _manifest.reset(token)
        if not context.stream:
            if isinstance(context.result, AgentResponse):
                await self._complete(manifest)
                context.result = _final(context.result, manifest_section(manifest))
            return
        source = context.result
        if not isinstance(source, ResponseStream):
            return

        async def updates():
            stream_token = _manifest.set(manifest)
            text: list[str] = []
            rendering = False
            message_id = str(uuid4())
            try:
                async with source:
                    async for update in source:
                        remaining = _collect_conclusion(update, text)
                        if any(
                            c.type == "function_call" and c.name == "render_output"
                            for c in remaining
                        ):
                            rendering = True
                        if remaining:
                            forwarded = copy(update)
                            forwarded.contents = remaining
                            yield forwarded
                    await self._complete(manifest)
                    body = "".join(text)
                    if rendering and body:
                        body = _without_rendered_text(body, await source.get_final_response())
                    conclusion = _conclusion(body, manifest_section(manifest))
                    if conclusion:
                        yield AgentResponseUpdate(
                            role="assistant",
                            message_id=message_id,
                            contents=[Content.from_text(conclusion)],
                        )
            finally:
                _manifest.reset(stream_token)

        async def finalizer(updates):
            response = await source.get_final_response()
            return _final(response, manifest_section(manifest))

        context.result = ResponseStream(updates(), finalizer=finalizer)
