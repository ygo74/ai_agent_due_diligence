"""Application service façade combining the report use cases.

This is the single object infrastructure adapters (such as the MAF tool
wrappers) need to construct and call; it hides the individual use case classes
behind one cohesive API.
"""

from __future__ import annotations

from .dtos import DossierHandle, ReportListing, ReportReadResult, ReportWriteResult
from .ports import ReportStorePort
from .usecases.initialize_dossier import InitializeDossierUseCase
from .usecases.list_reports import ListReportsUseCase
from .usecases.read_report import ReadReportUseCase
from .usecases.write_report import WriteReportUseCase


class ReportService:
    def __init__(self, store: ReportStorePort) -> None:
        self._initialize_dossier = InitializeDossierUseCase(store)
        self._write_report = WriteReportUseCase(store)
        self._read_report = ReadReportUseCase(store)
        self._list_reports = ListReportsUseCase(store)

    def initialize_dossier(self, label: str = "") -> DossierHandle:
        return self._initialize_dossier.execute(label)

    def write_report(self, dossier_id: str, relative_path: str, content: str) -> ReportWriteResult:
        return self._write_report.execute(dossier_id, relative_path, content)

    def read_report(self, dossier_id: str, relative_path: str) -> ReportReadResult:
        return self._read_report.execute(dossier_id, relative_path)

    def list_reports(self, dossier_id: str) -> ReportListing:
        return self._list_reports.execute(dossier_id)
