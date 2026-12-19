"""Tests for the reporting domain, application, and local-storage infrastructure.

These tests exercise `domain/`, `application/`, `infrastructure/storage/`, and
`infrastructure/agent_framework/report_tools.py` end to end: persistence
across service recreation, isolation between execution identities and
dossiers, denial when no execution identity is bound, path traversal /
absolute-path / drive-letter / backslash rejection, symlink escape rejection,
and atomic/concurrent/quota-respecting writes.

"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from maf_due_diligence_agent.application.service import ReportService  # noqa: E402
from maf_due_diligence_agent.domain.dossier import DossierId, RelativeReportPath  # noqa: E402
from maf_due_diligence_agent.domain.errors import (  # noqa: E402
    DossierNotFoundError,
    InvalidDossierIdError,
    InvalidExecutionIdentityError,
    InvalidReportPathError,
    MissingExecutionIdentityError,
    ReportQuotaExceededError,
    StorageIntegrityError,
)
from maf_due_diligence_agent.domain.execution import (  # noqa: E402
    ExecutionIdentity,
    current_execution_identity,
    execution_scope,
    try_current_execution_identity,
)
from maf_due_diligence_agent.infrastructure.agent_framework.report_tools import (  # noqa: E402
    make_report_tools,
    report_tools_for_service,
)
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore  # noqa: E402

ISSUER = "https://issuer.example.test/realm"


def _identity(subject: str, issuer: str = ISSUER) -> ExecutionIdentity:
    return ExecutionIdentity(issuer=issuer, subject=subject)


def _tools(root: Path, **quotas: int):
    return make_report_tools(root, **quotas)[:4]


# ---------------------------------------------------------------------------
# Persistence across service recreation
# ---------------------------------------------------------------------------


async def test_report_persists_after_service_recreation(tmp_path: Path) -> None:
    identity = _identity("user-1")

    init_d, write_r, read_r, list_r = _tools(tmp_path)
    with execution_scope(identity):
        dossier_id = (await init_d("due diligence 2026"))["dossier_id"]
        (await write_r(dossier_id, "deliverables/summary.md", "# Summary\n"))

    # Recreate the store and service (and therefore the tools) from scratch,
    # pointed at the same root, simulating a process restart.
    init_d2, write_r2, read_r2, list_r2 = _tools(tmp_path)
    with execution_scope(identity):
        read_back = await read_r2(dossier_id, "deliverables/summary.md")
        assert read_back["content"] == "# Summary\n"
        listing = await list_r2(dossier_id)
        assert listing["reports"] == [{"relative_path": "deliverables/summary.md", "byte_size": 10}]


# ---------------------------------------------------------------------------
# Isolation: identity (issuer/subject) and multiple dossiers per identity
# ---------------------------------------------------------------------------


async def test_same_identity_may_hold_multiple_independent_dossiers(tmp_path: Path) -> None:
    init_d, write_r, read_r, list_r = _tools(tmp_path)
    identity = _identity("user-1")
    with execution_scope(identity):
        dossier_a = (await init_d("alpha"))["dossier_id"]
        dossier_b = (await init_d("beta"))["dossier_id"]
        assert dossier_a != dossier_b

        (await write_r(dossier_a, "raw_findings/a.md", "alpha content"))
        (await write_r(dossier_b, "raw_findings/b.md", "beta content"))

        assert (await read_r(dossier_a, "raw_findings/a.md"))["content"] == "alpha content"
        assert (await read_r(dossier_b, "raw_findings/b.md"))["content"] == "beta content"
        assert [e["relative_path"] for e in (await list_r(dossier_a))["reports"]] == [
            "raw_findings/a.md"
        ]
        assert [e["relative_path"] for e in (await list_r(dossier_b))["reports"]] == [
            "raw_findings/b.md"
        ]


async def test_different_subjects_same_issuer_are_isolated(tmp_path: Path) -> None:
    init_d, write_r, read_r, list_r = _tools(tmp_path)

    with execution_scope(_identity("user-1")):
        dossier_id = (await init_d("private"))["dossier_id"]
        (await write_r(dossier_id, "deliverables/secret.md", "top secret"))

    with execution_scope(_identity("user-2")):
        with pytest.raises(DossierNotFoundError):
            (await read_r(dossier_id, "deliverables/secret.md"))
        with pytest.raises(DossierNotFoundError):
            (await list_r(dossier_id))
        with pytest.raises(DossierNotFoundError):
            (await write_r(dossier_id, "deliverables/secret.md", "overwritten"))


async def test_different_issuers_same_subject_are_isolated(tmp_path: Path) -> None:
    init_d, write_r, read_r, _list_r = _tools(tmp_path)

    with execution_scope(_identity("shared-subject", issuer="https://issuer-one.test")):
        dossier_id = (await init_d("issuer one"))["dossier_id"]
        (await write_r(dossier_id, "deliverables/notes.md", "issuer one notes"))

    with (
        execution_scope(_identity("shared-subject", issuer="https://issuer-two.test")),
        pytest.raises(DossierNotFoundError),
    ):
        (await read_r(dossier_id, "deliverables/notes.md"))


def test_hashed_identity_key_depends_on_both_issuer_and_subject() -> None:
    a = _identity("alice", issuer="https://i1.test")
    b = _identity("alice", issuer="https://i2.test")
    c = _identity("bob", issuer="https://i1.test")
    assert a.hashed_key != b.hashed_key
    assert a.hashed_key != c.hashed_key
    # stable for identical inputs
    assert a.hashed_key == _identity("alice", issuer="https://i1.test").hashed_key


# ---------------------------------------------------------------------------
# Missing execution identity is denied, never silently defaulted
# ---------------------------------------------------------------------------


def test_current_execution_identity_fails_without_scope() -> None:
    assert try_current_execution_identity() is None
    with pytest.raises(MissingExecutionIdentityError):
        current_execution_identity()


async def test_tools_deny_calls_outside_execution_scope(tmp_path: Path) -> None:
    init_d, write_r, read_r, list_r = _tools(tmp_path)
    with pytest.raises(MissingExecutionIdentityError):
        (await init_d("no context"))
    with pytest.raises(MissingExecutionIdentityError):
        (await write_r("whatever", "deliverables/x.md", "content"))
    with pytest.raises(MissingExecutionIdentityError):
        (await read_r("whatever", "deliverables/x.md"))
    with pytest.raises(MissingExecutionIdentityError):
        (await list_r("whatever"))


def test_execution_scope_restores_previous_binding_on_exit_and_on_error() -> None:
    outer = _identity("outer")
    inner = _identity("inner")
    with execution_scope(outer):
        assert current_execution_identity() is outer
        with pytest.raises(RuntimeError), execution_scope(inner):
            assert current_execution_identity() is inner
            raise RuntimeError("boom")
        assert current_execution_identity() is outer
    assert try_current_execution_identity() is None


async def test_execution_scope_is_isolated_across_concurrent_asyncio_tasks() -> None:
    results: dict[str, str] = {}

    async def run(name: str, delay: float) -> None:
        with execution_scope(_identity(name)):
            await asyncio.sleep(delay)
            results[name] = current_execution_identity().subject

    await asyncio.gather(run("task-a", 0.02), run("task-b", 0.0))
    assert results == {"task-a": "task-a", "task-b": "task-b"}
    assert try_current_execution_identity() is None


def test_invalid_execution_identity_rejected() -> None:
    with pytest.raises(InvalidExecutionIdentityError):
        ExecutionIdentity(issuer="", subject="user")
    with pytest.raises(InvalidExecutionIdentityError):
        ExecutionIdentity(issuer="https://issuer.test", subject="")
    with pytest.raises(InvalidExecutionIdentityError):
        ExecutionIdentity(issuer="bad\nissuer", subject="user")


# ---------------------------------------------------------------------------
# Dossier id validation and path traversal / escape rejection
# ---------------------------------------------------------------------------


def test_dossier_id_must_be_a_valid_opaque_identifier() -> None:
    DossierId.generate()  # does not raise
    with pytest.raises(InvalidDossierIdError):
        DossierId("../escape")
    with pytest.raises(InvalidDossierIdError):
        DossierId("short")
    with pytest.raises(InvalidDossierIdError):
        DossierId("has spaces not allowed")


@pytest.mark.parametrize(
    "raw",
    [
        "../../etc/passwd",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "deliverables\\..\\..\\secret.md",
        "deliverables/../../escape.md",
        "deliverables/../escape.md",
        "note.md",
        "deliverables/report.txt",
        "",
        "deliverables/\x00.md",
        "~root/deliverables/x.md",
        "unknown_area/x.md",
        "deliverables/",
        "deliverables/.",
        "deliverables/..",
    ],
)
def test_relative_report_path_rejects_unsafe_values(raw: str) -> None:
    with pytest.raises(InvalidReportPathError):
        RelativeReportPath.parse(raw)


def test_relative_report_path_accepts_well_formed_values() -> None:
    path = RelativeReportPath.parse("deliverables/sub/summary.md")
    assert path.area == "deliverables"
    assert path.segments == ("deliverables", "sub", "summary.md")


async def test_write_report_tool_rejects_traversal_and_leaves_no_trace(tmp_path: Path) -> None:
    init_d, write_r, _read_r, _list_r = _tools(tmp_path)
    with execution_scope(_identity("user-1")):
        dossier_id = (await init_d("demo"))["dossier_id"]
        with pytest.raises(InvalidReportPathError):
            (await write_r(dossier_id, "../../outside.md", "malicious"))
        with pytest.raises(InvalidReportPathError):
            (await write_r(dossier_id, "deliverables\\..\\..\\outside.md", "malicious"))
    escaped = tmp_path.parent / "outside.md"
    assert not escaped.exists()


# ---------------------------------------------------------------------------
# Symlink escape rejection (best-effort: skipped where the platform/user
# cannot create symlinks, e.g. Windows without Developer Mode/privilege).
# ---------------------------------------------------------------------------


def _symlink_or_skip(link_path: Path, target: Path, *, target_is_directory: bool) -> None:
    try:
        os.symlink(target, link_path, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted in this environment.")


async def test_symlinked_dossier_area_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    outside.mkdir()
    store = LocalReportStore(root, max_report_bytes=1_000, max_dossier_bytes=10_000)
    service = ReportService(store)
    identity = _identity("user-1")

    with execution_scope(identity):
        dossier_id = (await service.initialize_dossier("demo")).dossier_id

    dossier_dir = store.root / "identities" / identity.hashed_key / "dossiers" / dossier_id
    deliverables_dir = dossier_dir / "deliverables"
    deliverables_dir.rmdir()
    _symlink_or_skip(deliverables_dir, outside, target_is_directory=True)

    with execution_scope(identity), pytest.raises(StorageIntegrityError):
        (await service.write_report(dossier_id, "deliverables/evil.md", "payload"))
    assert not any(outside.iterdir())


async def test_symlinked_report_file_is_not_followed(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside_secret = tmp_path / "secret.md"
    outside_secret.write_text("do-not-leak", encoding="utf-8")
    store = LocalReportStore(root, max_report_bytes=1_000, max_dossier_bytes=10_000)
    service = ReportService(store)
    identity = _identity("user-1")

    with execution_scope(identity):
        dossier_id = (await service.initialize_dossier("demo")).dossier_id

    dossier_dir = store.root / "identities" / identity.hashed_key / "dossiers" / dossier_id
    link_path = dossier_dir / "deliverables" / "linked.md"
    _symlink_or_skip(link_path, outside_secret, target_is_directory=False)

    with execution_scope(identity):
        with pytest.raises(StorageIntegrityError):
            (await service.read_report(dossier_id, "deliverables/linked.md"))
        listing = await service.list_reports(dossier_id)
    assert listing.reports == ()


# ---------------------------------------------------------------------------
# Atomicity, concurrency safety, and quotas
# ---------------------------------------------------------------------------


async def test_write_is_atomic_and_leaves_no_temp_files(tmp_path: Path) -> None:
    init_d, write_r, read_r, _list_r = _tools(tmp_path)
    with execution_scope(_identity("user-1")):
        dossier_id = (await init_d("demo"))["dossier_id"]
        (await write_r(dossier_id, "deliverables/report.md", "version one"))
        (await write_r(dossier_id, "deliverables/report.md", "version two, longer than before"))
        assert (await read_r(dossier_id, "deliverables/report.md"))["content"] == (
            "version two, longer than before"
        )

    target_dir = next((tmp_path / "identities").rglob("deliverables"))
    leftovers = list(target_dir.glob(".tmp-*"))
    assert leftovers == []


async def test_concurrent_writes_to_distinct_reports_all_persist(tmp_path: Path) -> None:
    store = LocalReportStore(tmp_path, max_report_bytes=10_000, max_dossier_bytes=10_000_000)
    service = ReportService(store)
    identity = _identity("user-1")
    with execution_scope(identity):
        dossier_id = (await service.initialize_dossier("concurrent")).dossier_id

    async def write_one(index: int) -> None:
        with execution_scope(identity):
            (
                await service.write_report(
                    dossier_id, f"raw_findings/item-{index}.md", f"content {index}"
                )
            )

    await asyncio.gather(*(write_one(index) for index in range(20)))

    with execution_scope(identity):
        listing = await service.list_reports(dossier_id)
    assert len(listing.reports) == 20
    for index in range(20):
        with execution_scope(identity):
            result = await service.read_report(dossier_id, f"raw_findings/item-{index}.md")
        assert result.content == f"content {index}"


async def test_report_byte_quota_is_enforced(tmp_path: Path) -> None:
    init_d, write_r, _read_r, _list_r = _tools(
        tmp_path, max_report_bytes=10, max_dossier_bytes=1_000
    )
    with execution_scope(_identity("user-1")):
        dossier_id = (await init_d("demo"))["dossier_id"]
        with pytest.raises(ReportQuotaExceededError):
            (await write_r(dossier_id, "deliverables/big.md", "x" * 11))
        (await write_r(dossier_id, "deliverables/ok.md", "x" * 10))


async def test_dossier_byte_quota_is_enforced_and_rejected_write_does_not_persist(
    tmp_path: Path,
) -> None:
    init_d, write_r, _read_r, list_r = _tools(tmp_path, max_report_bytes=10, max_dossier_bytes=15)
    with execution_scope(_identity("user-1")):
        dossier_id = (await init_d("demo"))["dossier_id"]
        (await write_r(dossier_id, "deliverables/first.md", "x" * 10))
        with pytest.raises(ReportQuotaExceededError):
            (await write_r(dossier_id, "deliverables/second.md", "x" * 10))
        listing = await list_r(dossier_id)
    assert [e["relative_path"] for e in listing["reports"]] == ["deliverables/first.md"]


# ---------------------------------------------------------------------------
# MAF tool factory wiring
# ---------------------------------------------------------------------------


async def test_report_tools_for_service_accepts_a_preconstructed_service(tmp_path: Path) -> None:
    store = LocalReportStore(tmp_path)
    service = ReportService(store)
    init_d, write_r, read_r, list_r, _list_d = report_tools_for_service(service)
    with execution_scope(_identity("user-1")):
        dossier_id = (await init_d())["dossier_id"]
        (await write_r(dossier_id, "raw_findings/x.md", "hello"))
        assert (await read_r(dossier_id, "raw_findings/x.md"))["content"] == "hello"
        assert len((await list_r(dossier_id))["reports"]) == 1


def test_make_report_tools_returns_five_plain_callables(tmp_path: Path) -> None:
    tools = make_report_tools(tmp_path, 2_000_000, 50_000_000)
    assert len(tools) == 5
    names = [tool.__name__ for tool in tools]
    assert names == [
        "initialize_dossier",
        "write_report",
        "read_report",
        "list_reports",
        "list_dossiers",
    ]
    for tool in tools:
        assert callable(tool)
        assert tool.__doc__
