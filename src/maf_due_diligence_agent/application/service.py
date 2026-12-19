"""Application service façade combining the report use cases.

This is the single object infrastructure adapters (such as the MAF tool
wrappers) need to construct and call; it hides the individual use case classes
behind one cohesive API.
"""

from __future__ import annotations

from .dtos import DossierHandle, DossierListing, ReportListing, ReportReadResult, ReportWriteResult
from .ports import ReportStorePort
from .usecases.initialize_dossier import InitializeDossierUseCase
from .usecases.list_dossiers import ListDossiersUseCase
from .usecases.list_reports import ListReportsUseCase
from .usecases.read_report import ReadReportUseCase
from .usecases.write_report import WriteReportUseCase


class ReportService:
    def __init__(self, store: ReportStorePort) -> None:
        self._initialize_dossier = InitializeDossierUseCase(store)
        self._write_report = WriteReportUseCase(store)
        self._read_report = ReadReportUseCase(store)
        self._list_reports = ListReportsUseCase(store)
        self._list_dossiers = ListDossiersUseCase(store)

    async def initialize_dossier(self, label: str = "") -> DossierHandle:
        return await self._initialize_dossier.execute(label)

    async def write_report(
        self, dossier_id: str, relative_path: str, content: str
    ) -> ReportWriteResult:
        return await self._write_report.execute(dossier_id, relative_path, content)

    async def read_report(self, dossier_id: str, relative_path: str) -> ReportReadResult:
        return await self._read_report.execute(dossier_id, relative_path)

    async def list_reports(self, dossier_id: str) -> ReportListing:
        return await self._list_reports.execute(dossier_id)

    async def list_dossiers(self, limit: int = 20, cursor: str = "") -> DossierListing:
        return await self._list_dossiers.execute(limit, cursor)
