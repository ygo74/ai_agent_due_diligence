from __future__ import annotations

from fastapi import HTTPException, Request, status
from starlette.authentication import AuthCredentials, SimpleUser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ...domain.execution import ExecutionIdentity, execution_scope
from ...infrastructure.security.oauth import (
    OAuth2ResourceServer,
    Principal,
    TokenAuthorizationError,
)

_PUBLIC_PATHS = frozenset({"/", "/health", "/healthz"})


class OAuthMiddleware:
    def __init__(self, app: ASGIApp, resource_server: OAuth2ResourceServer) -> None:
        self.app = app
        self.resource_server = resource_server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in _PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope["headers"]
        }
        try:
            principal = await self.resource_server.authenticate(headers.get("authorization"))
        except TokenAuthorizationError as exc:
            code = status.HTTP_403_FORBIDDEN if exc.missing else status.HTTP_401_UNAUTHORIZED
            challenge = 'Bearer realm="agent", error="invalid_token"'
            if exc.missing:
                challenge = (
                    f'Bearer realm="agent", error="insufficient_{exc.missing}", '
                    f'error_description="Required {exc.missing}: {", ".join(exc.required)}"'
                )
            response = JSONResponse(
                {"detail": exc.message},
                status_code=code,
                headers={"WWW-Authenticate": challenge},
            )
            await response(scope, receive, send)
            return
        scope["user"] = SimpleUser(principal.authorization_key)
        scope["auth"] = AuthCredentials(principal.scopes)
        scope["state"] = {**scope.get("state", {}), "principal": principal}
        with execution_scope(ExecutionIdentity(issuer=principal.issuer, subject=principal.subject)):
            await self.app(scope, receive, send)


async def require_principal(request: Request) -> Principal:
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return principal


async def authorization_scope(request: Request) -> str:
    return (await require_principal(request)).authorization_key
