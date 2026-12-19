"""Outbound port for report storage.

Infrastructure adapters (e.g. a local filesystem store) implement this
protocol. The application layer depends only on this abstraction, never on a
concrete storage technology.
"""

from __future__ import annotations

from typing import Protocol

from ..domain.dossier import DossierId, DossierLabel, DossierSummary, RelativeReportPath
from ..domain.execution import ExecutionIdentity
from ..domain.report import ReportContent, ReportSummary


class ReportStorePort(Protocol):
    """Persistence boundary for dossiers and the Markdown reports inside them."""

    async def list_dossiers(self, identity: ExecutionIdentity) -> list[DossierSummary]:
        """List only dossiers owned by the execution identity."""
        ...

    async def initialize_dossier(
        self, identity: ExecutionIdentity, label: DossierLabel
    ) -> DossierId:
        """Create a new, empty dossier isolated to ``identity`` and return its id."""
        ...

    async def write_report(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
        content: ReportContent,
    ) -> ReportSummary:
        """Atomically write (or overwrite) a report inside an existing dossier."""
        ...

    async def read_report(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
    ) -> ReportContent:
        """Read a report's Markdown content from an existing dossier."""
        ...

    async def list_reports(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
    ) -> list[ReportSummary]:
        """List all reports currently stored inside an existing dossier."""
        ...
