from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient

from .config import Settings
from .instructions import load_instructions


def create_agent(settings: Settings) -> Agent:
    client = OpenAIChatClient(
        base_url=settings.openai_base_url(),
        api_key=settings.foundry_api_key or "not-configured",
        model=settings.foundry_model or "not-configured",
    )
    return Agent(
        client=client,
        name=settings.app_name,
        description="A containerized Microsoft Agent Framework agent.",
        instructions=load_instructions(settings),
    )
