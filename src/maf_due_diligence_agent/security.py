from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import HTTPException, Request, status
from jwt import PyJWKClient
from starlette.authentication import AuthCredentials, SimpleUser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import Settings

_PUBLIC_PATHS = frozenset({"/", "/health", "/healthz"})


@dataclass(frozen=True)
class Principal:
    subject: str
    claims: Mapping[str, Any]
    scopes: frozenset[str]
    roles: frozenset[str]


class OAuth2ResourceServer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._jwk_client: PyJWKClient | None = None

    async def startup(self) -> None:
        if not self.settings.auth_enabled:
            return
        if not self.settings.oauth_issuer or not self.settings.oauth_audience:
            raise RuntimeError("AUTH_ENABLED requires OAUTH_ISSUER and OAUTH_AUDIENCE.")
        jwks_url = self.settings.oauth_jwks_url
        if not jwks_url:
            discovery_url = (
                f"{self.settings.oauth_issuer.rstrip('/')}/.well-known/openid-configuration"
            )
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(discovery_url)
                response.raise_for_status()
                jwks_url = str(response.json()["jwks_uri"])
        self._jwk_client = PyJWKClient(jwks_url, cache_jwk_set=True)

    async def authenticate(self, authorization: str | None) -> Principal:
        if not self.settings.auth_enabled:
            return Principal("development", {}, frozenset(), frozenset())
        if not authorization or not authorization.lower().startswith("bearer "):
            raise TokenAuthorizationError("Missing bearer token.")
        token = authorization[7:].strip()
        if not token:
            raise TokenAuthorizationError("Missing bearer token.")
        if self._jwk_client is None:
            raise RuntimeError("OAuth2 resource server was not initialized.")
        try:
            signing_key = await asyncio.to_thread(self._jwk_client.get_signing_key_from_jwt, token)
            claims = await asyncio.to_thread(
                jwt.decode,
                token,
                signing_key.key,
                algorithms=list(self.settings.algorithms),
                audience=self.settings.oauth_audience,
                issuer=self.settings.oauth_issuer,
                leeway=self.settings.oauth_leeway_seconds,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except (jwt.PyJWTError, ValueError) as exc:
            raise TokenAuthorizationError("Invalid or expired access token.") from exc

        subject = str(claims.get("sub", ""))
        scopes = _token_scopes(claims)
        roles = _token_roles(claims, self.settings.oauth_audience, self.settings.oauth_roles_claim)
        missing_scopes = self.settings.required_scopes - scopes
        missing_roles = self.settings.required_roles - roles
        if missing_scopes:
            raise TokenAuthorizationError(
                "Insufficient token scope.", missing="scope", required=sorted(missing_scopes)
            )
        if missing_roles:
            raise TokenAuthorizationError(
                "Required role is missing.", missing="role", required=sorted(missing_roles)
            )
        return Principal(subject=subject, claims=claims, scopes=scopes, roles=roles)


class TokenAuthorizationError(Exception):
    def __init__(
        self,
        message: str,
        *,
        missing: str | None = None,
        required: Iterable[str] = (),
    ) -> None:
        super().__init__(message)
        self.message = message
        self.missing = missing
        self.required = tuple(required)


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
            status_code = status.HTTP_403_FORBIDDEN if exc.missing else status.HTTP_401_UNAUTHORIZED
            response_headers = {"WWW-Authenticate": 'Bearer realm="agent", error="invalid_token"'}
            if exc.missing:
                response_headers["WWW-Authenticate"] = (
                    f'Bearer realm="agent", error="insufficient_{exc.missing}", '
                    f'error_description="Required {exc.missing}: {", ".join(exc.required)}"'
                )
            response = JSONResponse(
                {"detail": exc.message}, status_code=status_code, headers=response_headers
            )
            await response(scope, receive, send)
            return
        scope["user"] = SimpleUser(principal.subject)
        scope["auth"] = AuthCredentials(principal.scopes)
        scope["state"] = {**scope.get("state", {}), "principal": principal}
        await self.app(scope, receive, send)


async def require_principal(request: Request) -> Principal:
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return principal


async def authorization_scope(request: Request) -> str:
    principal = await require_principal(request)
    return principal.subject


def _token_scopes(claims: Mapping[str, Any]) -> frozenset[str]:
    raw = claims.get("scope") or claims.get("scp") or []
    if isinstance(raw, str):
        values = raw.split()
    elif isinstance(raw, list):
        values = raw
    else:
        values = []
    return frozenset(str(value) for value in values)


def _token_roles(claims: Mapping[str, Any], audience: str, configured_claim: str) -> frozenset[str]:
    values: set[str] = set()
    if configured_claim:
        values.update(_strings(_claim_path(claims, configured_claim)))
    realm = claims.get("realm_access")
    if isinstance(realm, Mapping):
        values.update(_strings(realm.get("roles")))
    resources = claims.get("resource_access")
    if isinstance(resources, Mapping):
        client = resources.get(audience)
        if isinstance(client, Mapping):
            values.update(_strings(client.get("roles")))
    return frozenset(values)


def _claim_path(claims: Mapping[str, Any], path: str) -> Any:
    current: Any = claims
    for segment in path.split("."):
        if not isinstance(current, Mapping):
            return None
        current = current.get(segment)
    return current


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value]
    return []
