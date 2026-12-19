"""Use case: list every Markdown report stored inside an existing dossier."""

from __future__ import annotations

from ...domain.dossier import DossierId
from ...domain.execution import current_execution_identity
from ..dtos import ReportEntry, ReportListing
from ..ports import ReportStorePort


class ListReportsUseCase:
    def __init__(self, store: ReportStorePort) -> None:
        self._store = store

    async def execute(self, dossier_id: str) -> ReportListing:
        identity = current_execution_identity()
        dossier = DossierId(dossier_id)
        summaries = await self._store.list_reports(identity, dossier)
        entries = tuple(
            ReportEntry(
                relative_path=summary.relative_path, byte_size=summary.byte_size, url=summary.url
            )
            for summary in summaries
        )
        return ReportListing(dossier_id=str(dossier), reports=entries)
