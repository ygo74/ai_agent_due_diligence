from __future__ import annotations

from contextlib import asynccontextmanager

from agent_framework import Agent
from agent_framework_ag_ui import add_agent_framework_fastapi_endpoint
from agent_framework_hosting import AgentState
from fastapi import Depends, FastAPI
from starlette.routing import Mount

from ..application.service import ReportService
from ..infrastructure.agent_framework.factory import create_agent
from ..infrastructure.agent_framework.report_tools import report_tools_for_service
from ..infrastructure.config.settings import Settings
from ..infrastructure.search.mcp import PublicResearchGateway
from ..infrastructure.security.oauth import OAuth2ResourceServer
from ..infrastructure.skills.provider import create_skills_provider
from ..presentation.http.reports import reports_router
from ..presentation.http.security import OAuthMiddleware, authorization_scope, require_principal
from ..presentation.protocols.a2a import create_a2a_application
from ..presentation.protocols.ag_ui import StudyAGUIAgent
from ..presentation.protocols.mcp import create_mcp_application
from ..presentation.protocols.responses import responses_router
from .report_store import create_report_store, report_store_lifespan


def create_app(settings: Settings | None = None, *, agent: Agent | None = None) -> FastAPI:
    settings = settings or Settings()
    providers = []
    metadata = []
    if settings.skills_enabled:
        provider, metadata = create_skills_provider(settings.skills_path, settings.skill_names)
        providers.append(provider)
    research = PublicResearchGateway(settings)
    report_store = create_report_store(settings)
    report_service = ReportService(report_store)
    report_tools = report_tools_for_service(report_service, require_study_choice=True)
    if agent is None:
        agent = create_agent(
            settings,
            tools=[*report_tools, *research.tools()],
            context_providers=providers,
            report_service=report_service,
        )
    agent_state = AgentState(agent)
    resource_server = OAuth2ResourceServer(settings)
    mcp_app = create_mcp_application(agent, settings.public_base_url)
    mcp_mount = Mount("/mcp", app=mcp_app, name="mcp")
    mcp_started = False
    a2a_mounted = False

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal a2a_mounted, mcp_started, mcp_app
        if mcp_started:
            mcp_app = create_mcp_application(agent, settings.public_base_url)
            mcp_mount.app = mcp_app
        mcp_started = True
        await resource_server.startup()
        async with report_store_lifespan(report_store):
            try:
                await research.connect()
                if not a2a_mounted:
                    a2a_app = await create_a2a_application(agent, settings, metadata)
                    app.mount("/a2a", a2a_app, name="a2a")
                    a2a_mounted = True
                async with mcp_app.router.lifespan_context(mcp_app):
                    yield
            finally:
                await research.close()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.agent = agent
    app.state.agent_state = agent_state
    app.state.skill_metadata = metadata
    app.state.report_tools = report_tools
    app.state.report_store = report_store
    app.state.report_service = report_service
    app.state.research = research

    @app.get("/", include_in_schema=False)
    async def service_info() -> dict[str, object]:
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "endpoints": {
                "responses": "/v1/responses",
                "mcp": "/mcp/",
                "a2a": "/a2a/",
                "ag_ui": "/ag-ui",
            },
        }

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "model_configured": settings.model_configured,
            "oauth_enabled": settings.auth_enabled,
        }

    app.include_router(reports_router(report_service))
    app.include_router(
        responses_router(
            agent,
            agent_state,
            progress_enabled=settings.responses_progress_enabled,
            progress_skill_names=frozenset(skill["name"] for skill in metadata),
        )
    )
    add_agent_framework_fastapi_endpoint(
        app,
        StudyAGUIAgent(agent, report_service),
        path="/ag-ui",
        dependencies=[Depends(require_principal)],
        authorization_scope_resolver=authorization_scope,
    )
    app.router.routes.append(mcp_mount)
    app.add_middleware(OAuthMiddleware, resource_server=resource_server)
    return app
