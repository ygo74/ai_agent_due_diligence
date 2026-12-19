import json

import pytest

from maf_due_diligence_agent.application.service import ReportService
from maf_due_diligence_agent.domain.dossier import DossierId
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore


def identity(subject="alice"):
    return ExecutionIdentity("https://issuer.test", subject)


async def test_local_dossier_listing_is_persistent_identity_filtered_and_paginated(tmp_path):
    service = ReportService(LocalReportStore(tmp_path))
    with execution_scope(identity()):
        ids = [(await service.initialize_dossier("same label")).dossier_id for _ in range(3)]
    with execution_scope(identity("bob")):
        assert (await service.list_dossiers()).dossiers == ()
        await service.initialize_dossier("private to bob")
    recreated = ReportService(LocalReportStore(tmp_path))
    with execution_scope(identity()):
        first = await recreated.list_dossiers(limit=2)
        second = await recreated.list_dossiers(limit=2, cursor=first.next_cursor)
        assert {d["dossier_id"] for d in first.dossiers + second.dossiers} == set(ids)
        assert all(d["label"] == "same label" for d in first.dossiers + second.dossiers)
        assert second.next_cursor == ""
    with execution_scope(identity("bob")), pytest.raises(ValueError, match="cursor"):
        await recreated.list_dossiers(cursor=first.next_cursor)


@pytest.mark.parametrize(
    "limit,cursor",
    [
        (0, ""),
        (51, ""),
        (True, ""),
        (1.0, ""),
        (1, "malformed!"),
        (1, "x" * 513),
        (1, 42),
        (1, None),
        (1, "bnVsbA=="),
    ],
)
async def test_dossier_listing_rejects_invalid_limits_and_cursors(tmp_path, limit, cursor):
    with execution_scope(identity()), pytest.raises(ValueError):
        await ReportService(LocalReportStore(tmp_path)).list_dossiers(limit=limit, cursor=cursor)


async def test_local_listing_skips_invalid_metadata_and_accepts_older_managed_dossiers(tmp_path):
    owner = identity()
    store = LocalReportStore(tmp_path)
    directory = tmp_path / "identities" / owner.hashed_key / "dossiers"
    directory.mkdir(parents=True)
    old_id = DossierId.generate()
    old = directory / str(old_id)
    old.mkdir()
    (old / "_dossier.json").write_text(json.dumps({"label": "older", "created_at": 1}))
    malformed = directory / str(DossierId.generate())
    malformed.mkdir()
    (malformed / "_dossier.json").write_text("not JSON")
    missing = directory / str(DossierId.generate())
    missing.mkdir()
    with execution_scope(owner):
        assert (await ReportService(store).list_dossiers()).dossiers == (
            {
                "dossier_id": str(old_id),
                "label": "older",
                "created_at": "1970-01-01T00:00:01+00:00",
            },
        )
        (old / "_dossier.json").write_text(json.dumps({"label": "older"}))
        listing = await ReportService(store).list_dossiers()
        (entry,) = listing.dossiers
        assert entry["dossier_id"] == str(old_id)
        assert listing.display_label(entry) == "older — date de création indisponible"


async def test_local_listing_does_not_follow_symlinked_metadata(tmp_path):
    owner = identity()
    store = LocalReportStore(tmp_path / "root")
    directory = (
        store.root / "identities" / owner.hashed_key / "dossiers" / str(DossierId.generate())
    )
    directory.mkdir(parents=True)
    external = tmp_path / "outside.json"
    external.write_text(json.dumps({"label": "must-not-be-read"}))
    try:
        (directory / "_dossier.json").symlink_to(external)
    except OSError:
        pytest.skip("Symlinks unavailable")
    with execution_scope(owner):
        assert (await ReportService(store).list_dossiers()).dossiers == ()
