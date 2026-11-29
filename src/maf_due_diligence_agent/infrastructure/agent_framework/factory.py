from collections.abc import Sequence
from typing import Any

from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient

from ..config.instructions import load_instructions
from ..config.settings import Settings


def create_agent(
    settings: Settings, *, tools: Sequence[Any] = (), context_providers: Sequence[Any] = ()
) -> Agent:
    client = OpenAIChatClient(
        base_url=settings.openai_base_url(),
        api_key=settings.foundry_api_key or "not-configured",
        model=settings.foundry_model or "not-configured",
    )
    return Agent(
        client=client,
        name=settings.app_name,
        description="Banking supplier diligence with evidence, risk analysis and human review.",
        instructions=load_instructions(settings),
        tools=list(tools),
        context_providers=list(context_providers),
    )
