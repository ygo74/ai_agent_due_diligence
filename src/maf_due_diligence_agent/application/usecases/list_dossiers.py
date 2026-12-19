"""List authorized dossiers with an identity-bound continuation cursor."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import UTC

from ...domain.execution import current_execution_identity
from ..dtos import DossierListing
from ..ports import ReportStorePort


class ListDossiersUseCase:
    def __init__(self, store: ReportStorePort) -> None:
        self._store = store

    async def execute(self, limit: int = 20, cursor: str = "") -> DossierListing:
        identity = current_execution_identity()
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Dossier listing limit must be between 1 and 50.")
        if not isinstance(cursor, str):
            raise ValueError("Invalid dossier listing cursor.")
        offset = 0
        if cursor:
            try:
                if len(cursor) > 512:
                    raise ValueError
                payload = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
                offset = payload["offset"]
                if (
                    payload["identity"] != identity.hashed_key
                    or type(offset) is not int
                    or offset < 0
                ):
                    raise ValueError
            except (ValueError, TypeError, KeyError, binascii.Error) as exc:
                raise ValueError("Invalid dossier listing cursor.") from exc
        dossiers = sorted(await self._store.list_dossiers(identity), key=lambda d: d.dossier_id)
        page = dossiers[offset : offset + limit]
        next_cursor = ""
        if offset + limit < len(dossiers):
            next_cursor = base64.urlsafe_b64encode(
                json.dumps({"identity": identity.hashed_key, "offset": offset + limit}).encode()
            ).decode()
        return DossierListing(
            dossiers=tuple(
                {
                    "dossier_id": d.dossier_id,
                    "label": d.label,
                    "created_at": d.created_at.astimezone(UTC).isoformat() if d.created_at else "",
                }
                for d in page
            ),
            next_cursor=next_cursor,
        )
