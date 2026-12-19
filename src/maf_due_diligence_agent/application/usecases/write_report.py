"""Use case: write (or overwrite) a Markdown report inside an existing dossier."""

from __future__ import annotations

from ...domain.dossier import DossierId, RelativeReportPath
from ...domain.execution import current_execution_identity
from ...domain.report import ReportContent
from ..dtos import ReportWriteResult
from ..ports import ReportStorePort


class WriteReportUseCase:
    def __init__(self, store: ReportStorePort) -> None:
        self._store = store

    async def execute(self, dossier_id: str, relative_path: str, content: str) -> ReportWriteResult:
        identity = current_execution_identity()
        dossier = DossierId(dossier_id)
        path = RelativeReportPath.parse(relative_path)
        report_content = ReportContent(content)
        summary = await self._store.write_report(identity, dossier, path, report_content)
        return ReportWriteResult(
            dossier_id=str(dossier),
            relative_path=summary.relative_path,
            byte_size=summary.byte_size,
            url=summary.url,
        )
