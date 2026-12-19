"""Use case: create a new, isolated dossier for the current execution identity."""

from __future__ import annotations

from ...domain.dossier import DossierLabel
from ...domain.execution import current_execution_identity
from ..dtos import DossierHandle
from ..ports import ReportStorePort


class InitializeDossierUseCase:
    def __init__(self, store: ReportStorePort) -> None:
        self._store = store

    async def execute(self, label: str = "") -> DossierHandle:
        identity = current_execution_identity()
        dossier_label = DossierLabel(label)
        dossier_id = await self._store.initialize_dossier(identity, dossier_label)
        return DossierHandle(dossier_id=str(dossier_id), label=str(dossier_label))
