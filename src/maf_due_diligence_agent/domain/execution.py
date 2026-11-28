"""Execution identity and its context-local binding.

``ExecutionIdentity`` is a pure value object: the authenticated issuer and
subject the current execution runs as. It never stores caller-supplied
free-form identity fields beyond issuer/subject, and it never leaks raw
values into storage paths — :attr:`ExecutionIdentity.hashed_key` is the only
thing infrastructure code is allowed to use to derive a persistent, isolated
storage root.

Middleware (owned by the parent application layer) authenticates a caller and
wraps the downstream call with :func:`execution_scope`. Domain and
application use cases never accept an identity as an explicit tool argument;
they always read it from this context via :func:`current_execution_identity`,
which keeps callers from ever being able to pass (or spoof) someone else's
identity through a tool call.

Built on :mod:`contextvars`, so it is safe across ``asyncio`` tasks: each task
created with ``asyncio.create_task``/``TaskGroup`` copies the context at
creation time, so concurrently running tasks each see their own bound
identity and cannot observe or clobber another task's value. A single
``with execution_scope(identity): await app(...)`` wrapped around an entire
ASGI call (including streaming responses) keeps the binding active for the
whole request, since everything inside runs in that same task's context.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass

from .errors import InvalidExecutionIdentityError, MissingExecutionIdentityError

# Unit separator control character: exceedingly unlikely to appear in an issuer
# or subject claim, used to prevent ("a", "bc") and ("ab", "c") from hashing
# the same way.
_JOIN_SEPARATOR = "\x1f"
_MAX_COMPONENT_LENGTH = 512
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class ExecutionIdentity:
    """The authenticated issuer and subject the current execution runs as."""

    issuer: str
    subject: str

    def __post_init__(self) -> None:
        _validate_component(self.issuer, "issuer")
        _validate_component(self.subject, "subject")

    @property
    def hashed_key(self) -> str:
        """Stable, opaque, non-reversible key used to isolate storage roots."""
        payload = f"{self.issuer}{_JOIN_SEPARATOR}{self.subject}".encode()
        return hashlib.sha256(payload).hexdigest()


def _validate_component(value: str, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidExecutionIdentityError(
            f"Execution identity {field} must be a non-empty string."
        )
    if len(value) > _MAX_COMPONENT_LENGTH:
        raise InvalidExecutionIdentityError(
            f"Execution identity {field} exceeds the maximum allowed length."
        )
    if _CONTROL_CHARS.search(value):
        raise InvalidExecutionIdentityError(
            f"Execution identity {field} must not contain control characters."
        )


_current_identity: ContextVar[ExecutionIdentity] = ContextVar("maf_report_execution_identity")


@contextmanager
def execution_scope(identity: ExecutionIdentity) -> Iterator[ExecutionIdentity]:
    """Bind ``identity`` as the current execution identity for the ``with`` block.

    Restores the previous binding (or unbinds entirely) on exit, including when
    the block raises.
    """
    if not isinstance(identity, ExecutionIdentity):
        raise TypeError("execution_scope() requires an ExecutionIdentity instance.")
    token: Token[ExecutionIdentity] = _current_identity.set(identity)
    try:
        yield identity
    finally:
        _current_identity.reset(token)


def current_execution_identity() -> ExecutionIdentity:
    """Return the identity bound by the nearest enclosing :func:`execution_scope`.

    Raises :class:`MissingExecutionIdentityError` if no identity is bound, so
    reporting tools fail closed instead of operating without isolation.
    """
    try:
        return _current_identity.get()
    except LookupError as exc:
        raise MissingExecutionIdentityError(
            "No execution identity is bound to the current context. Wrap the "
            "call with `execution_scope(identity)` before invoking report tools."
        ) from exc


def try_current_execution_identity() -> ExecutionIdentity | None:
    """Return the bound identity, or ``None`` if no identity is bound."""
    return _current_identity.get(None)
