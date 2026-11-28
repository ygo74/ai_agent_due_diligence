from .infrastructure.security.oauth import (
    OAuth2ResourceServer,
    Principal,
    TokenAuthorizationError,
    _token_roles,
    _token_scopes,
)
from .presentation.http.security import OAuthMiddleware, authorization_scope, require_principal

__all__ = [
    "OAuth2ResourceServer",
    "Principal",
    "TokenAuthorizationError",
    "OAuthMiddleware",
    "authorization_scope",
    "require_principal",
    "_token_roles",
    "_token_scopes",
]
