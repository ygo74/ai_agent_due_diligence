"""Domain-level errors for the reporting bounded context.

These errors carry no framework, transport, or storage details. Application and
infrastructure code is expected to catch and translate them as needed.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base class for all reporting domain errors."""


class InvalidExecutionIdentityError(DomainError):
    """Raised when an execution identity is malformed."""


class MissingExecutionIdentityError(DomainError):
    """Raised when an operation requires an execution identity but none is bound."""


class InvalidDossierIdError(DomainError):
    """Raised when a dossier id is not a valid opaque identifier."""


class InvalidDossierLabelError(DomainError):
    """Raised when a human-readable dossier label is malformed."""


class InvalidReportPathError(DomainError):
    """Raised when a report's relative path violates the allowed shape or area."""


class InvalidReportContentError(DomainError):
    """Raised when report content is not valid Markdown text."""


class DossierNotFoundError(DomainError):
    """Raised when a dossier cannot be found for the active execution identity."""


class ReportNotFoundError(DomainError):
    """Raised when a report cannot be found inside an existing dossier."""


class ReportQuotaExceededError(DomainError):
    """Raised when a write would exceed a per-report or per-dossier byte quota."""


class StorageUnavailableError(DomainError):
    """Raised when the configured report storage cannot complete an operation."""


class StorageConflictError(DomainError):
    """Raised when a stored artifact conflicts with the requested mutation."""


class StorageIntegrityError(DomainError):
    """Raised when storage detects a path escape, symlink, or traversal attempt."""
