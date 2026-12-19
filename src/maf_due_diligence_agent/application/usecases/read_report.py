"""Use case: read a Markdown report's content from an existing dossier."""

from __future__ import annotations

from ...domain.dossier import DossierId, RelativeReportPath
from ...domain.execution import current_execution_identity
from ..dtos import ReportReadResult
from ..ports import ReportStorePort


class ReadReportUseCase:
    def __init__(self, store: ReportStorePort) -> None:
        self._store = store

    async def execute(self, dossier_id: str, relative_path: str) -> ReportReadResult:
        identity = current_execution_identity()
        dossier = DossierId(dossier_id)
        path = RelativeReportPath.parse(relative_path)
        content = await self._store.read_report(identity, dossier, path)
        return ReportReadResult(
            dossier_id=str(dossier),
            relative_path=path.value,
            content=content.text,
        )
