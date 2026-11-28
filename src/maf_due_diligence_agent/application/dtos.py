"""Application-layer DTOs returned by use cases.

These are plain, serialization-friendly dataclasses. Infrastructure adapters
(e.g. the MAF tool wrappers) convert them to dicts/strings for tool output;
they carry no framework types themselves.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DossierHandle:
    """Returned when a new dossier is created."""

    dossier_id: str
    label: str

    def as_dict(self) -> dict[str, str]:
        return {"dossier_id": self.dossier_id, "label": self.label}


@dataclass(frozen=True, slots=True)
class ReportWriteResult:
    """Returned after a report is written."""

    dossier_id: str
    relative_path: str
    byte_size: int

    def as_dict(self) -> dict[str, str | int]:
        return {
            "dossier_id": self.dossier_id,
            "relative_path": self.relative_path,
            "byte_size": self.byte_size,
        }


@dataclass(frozen=True, slots=True)
class ReportReadResult:
    """Returned after a report is read."""

    dossier_id: str
    relative_path: str
    content: str

    def as_dict(self) -> dict[str, str]:
        return {
            "dossier_id": self.dossier_id,
            "relative_path": self.relative_path,
            "content": self.content,
        }


@dataclass(frozen=True, slots=True)
class ReportEntry:
    """A single entry in a dossier listing."""

    relative_path: str
    byte_size: int

    def as_dict(self) -> dict[str, str | int]:
        return {"relative_path": self.relative_path, "byte_size": self.byte_size}


@dataclass(frozen=True, slots=True)
class ReportListing:
    """Returned when listing all reports in a dossier."""

    dossier_id: str
    reports: tuple[ReportEntry, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "dossier_id": self.dossier_id,
            "reports": [entry.as_dict() for entry in self.reports],
        }
