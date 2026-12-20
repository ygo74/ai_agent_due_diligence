from collections.abc import Sequence
from typing import Any

from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient

from ...application.service import ReportService
from ..config.instructions import load_instructions
from ..config.settings import Settings
from .report_manifest import ReportManifestMiddleware
from .study_workflow import InteractionInstructions, StudyWorkflowGuard, study_workflow_middleware


def create_agent(
    settings: Settings,
    *,
    tools: Sequence[Any] = (),
    context_providers: Sequence[Any] = (),
    study_workflow_guard: StudyWorkflowGuard | None = None,
    report_service: ReportService | None = None,
) -> Agent:
    client = OpenAIChatClient(
        base_url=settings.openai_base_url(),
        api_key=settings.foundry_api_key or "not-configured",
        model=settings.foundry_model or "not-configured",
    )
    study_agent_middleware = study_workflow_middleware(
        study_workflow_guard, report_service=report_service
    )

    return Agent(
        client=client,
        name=settings.app_name,
        description="Banking supplier diligence with evidence, risk analysis and human review.",
        instructions=load_instructions(settings),
        tools=list(tools),
        context_providers=[*context_providers, InteractionInstructions("interactive_ui")],
        middleware=[study_agent_middleware, ReportManifestMiddleware(report_service)],
    )
