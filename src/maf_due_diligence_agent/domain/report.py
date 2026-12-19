"""Report content and summary value objects."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import InvalidReportContentError


@dataclass(frozen=True, slots=True)
class ReportContent:
    """Validated Markdown report content."""

    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise InvalidReportContentError("Report content must be a string.")

    @property
    def byte_size(self) -> int:
        return len(self.text.encode("utf-8"))


@dataclass(frozen=True, slots=True)
class ReportSummary:
    """Summary of a single stored report, as returned by listings."""

    relative_path: str
    byte_size: int
    url: str = ""
