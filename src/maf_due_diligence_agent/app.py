from __future__ import annotations

from contextlib import asynccontextmanager

from agent_framework_ag_ui import add_agent_framework_fastapi_endpoint
from agent_framework_hosting import AgentState
from fastapi import Depends, FastAPI

from .agent import create_agent
from .config import Settings
from .mcp_endpoint import create_mcp_application
from .protocols import create_a2a_application, responses_router
from .security import OAuth2ResourceServer, OAuthMiddleware, authorization_scope, require_principal


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    agent = create_agent(settings)
    agent_state = AgentState(agent)
    resource_server = OAuth2ResourceServer(settings)
    mcp_app = create_mcp_application(agent)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await resource_server.startup()
        a2a_app = await create_a2a_application(agent, settings)
        app.mount("/a2a", a2a_app, name="a2a")
        async with mcp_app.router.lifespan_context(mcp_app):
            yield

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.agent = agent
    app.state.agent_state = agent_state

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

    app.include_router(responses_router(agent, agent_state))
    add_agent_framework_fastapi_endpoint(
        app,
        agent,
        path="/ag-ui",
        dependencies=[Depends(require_principal)],
        authorization_scope_resolver=authorization_scope,
    )
    app.mount("/mcp", mcp_app, name="mcp")
    app.add_middleware(OAuthMiddleware, resource_server=resource_server)
    return app


app = create_app()
