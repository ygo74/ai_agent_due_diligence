"""Dossier identity and report path value objects.

A dossier is an opaque, server-generated container that isolates a set of
related reports. Callers never choose or construct dossier ids; they only
ever receive one back from ``initialize_dossier`` and pass it through
verbatim. The same execution identity may hold any number of dossiers.

Report paths are constrained to a small set of named areas so that tools can
never address storage outside the sanctioned layout, and are restricted to
Markdown files only.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime

from .errors import InvalidDossierIdError, InvalidDossierLabelError, InvalidReportPathError

#: Areas a report's relative path may start with. Intentionally small and
#: explicit; extend here (not by relaxing the pattern) if more areas are
#: approved.
ALLOWED_REPORT_AREAS: frozenset[str] = frozenset({"raw_findings", "deliverables"})

_DOSSIER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_SEGMENT_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9 ._-]{0,118}[A-Za-z0-9])?$")
_MAX_PATH_SEGMENTS = 8
_MAX_LABEL_LENGTH = 200
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class DossierId:
    """Opaque, validated dossier identifier."""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _DOSSIER_ID_PATTERN.fullmatch(self.value):
            raise InvalidDossierIdError(
                f"Dossier id is not a valid opaque identifier: {self.value!r}"
            )

    @classmethod
    def generate(cls) -> DossierId:
        """Create a new, cryptographically random opaque dossier id."""
        return cls(secrets.token_urlsafe(24))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class DossierSummary:
    """A caller-authorized dossier available for resuming an assessment."""

    dossier_id: str
    label: str
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class DossierLabel:
    """Optional, free-text, human-readable label attached to a dossier."""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str):
            raise InvalidDossierLabelError("Dossier label must be a string.")
        if len(self.value) > _MAX_LABEL_LENGTH:
            raise InvalidDossierLabelError("Dossier label exceeds the maximum allowed length.")
        if _CONTROL_CHARS.search(self.value):
            raise InvalidDossierLabelError("Dossier label must not contain control characters.")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class RelativeReportPath:
    """A validated, relative, area-constrained Markdown report path."""

    value: str
    segments: tuple[str, ...]

    @classmethod
    def parse(cls, raw: str) -> RelativeReportPath:
        if not isinstance(raw, str) or not raw:
            raise InvalidReportPathError("Report path must be a non-empty string.")
        if "\x00" in raw:
            raise InvalidReportPathError("Report path must not contain null bytes.")
        if "\\" in raw:
            raise InvalidReportPathError("Report path must use forward slashes only.")
        if raw.startswith("/") or raw.startswith("~"):
            raise InvalidReportPathError("Report path must be relative.")
        if re.match(r"^[A-Za-z]:", raw):
            raise InvalidReportPathError("Report path must not include a drive letter.")

        segments = tuple(raw.split("/"))
        if len(segments) < 2 or len(segments) > _MAX_PATH_SEGMENTS:
            raise InvalidReportPathError(
                "Report path must include an area and a file name, e.g. 'deliverables/summary.md'."
            )
        for segment in segments:
            if segment in ("", ".", ".."):
                raise InvalidReportPathError(
                    "Report path must not contain empty or traversal segments."
                )
            if not _SEGMENT_PATTERN.fullmatch(segment):
                raise InvalidReportPathError(f"Report path segment is not allowed: {segment!r}")
        if segments[0] not in ALLOWED_REPORT_AREAS:
            raise InvalidReportPathError(
                f"Report path must start with one of: {sorted(ALLOWED_REPORT_AREAS)}"
            )
        if not segments[-1].lower().endswith(".md"):
            raise InvalidReportPathError("Only Markdown (.md) report files are allowed.")

        return cls(raw, segments)

    @property
    def area(self) -> str:
        return self.segments[0]

    def __str__(self) -> str:
        return self.value
