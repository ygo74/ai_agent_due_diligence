"""Local filesystem implementation of :class:`ReportStorePort`.

Storage layout::

    <root>/identities/<sha256(issuer + subject)>/dossiers/<dossier_id>/_dossier.json
    <root>/identities/<...>/dossiers/<dossier_id>/raw_findings/*.md
    <root>/identities/<...>/dossiers/<dossier_id>/deliverables/*.md

Guarantees provided by this adapter:

* Root isolation: every path is namespaced under a hash of the caller's
  issuer + subject, so one identity can never read or enumerate another
  identity's dossiers, even by guessing a dossier id.
* Opaque dossiers: dossier ids are server-generated; any identity may hold
  any number of dossiers.
* Path containment: every resolved path is checked against the resolved
  storage root, and any symlink encountered anywhere along a managed path
  (including the final target) is rejected, both for reads and writes.
* Atomic writes: content is written to a sibling temporary file and moved
  into place with ``os.replace``, which is atomic on POSIX and Windows for a
  same-volume rename.
* Concurrency safety: a per-(identity, dossier) in-process lock serializes
  writers so quota checks and writes are not racy.
* Quotas: a per-report byte cap and a per-dossier aggregate byte cap are
  enforced before any bytes are written.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from ...domain.dossier import (
    ALLOWED_REPORT_AREAS,
    DossierId,
    DossierLabel,
    DossierSummary,
    RelativeReportPath,
)
from ...domain.errors import (
    DomainError,
    DossierNotFoundError,
    ReportNotFoundError,
    ReportQuotaExceededError,
    StorageIntegrityError,
)
from ...domain.execution import ExecutionIdentity
from ...domain.report import ReportContent, ReportSummary
from .report_urls import local_report_url, validate_report_base_url

_METADATA_FILE_NAME = "_dossier.json"
_IDENTITIES_DIR_NAME = "identities"
_DOSSIERS_DIR_NAME = "dossiers"
_MAX_DOSSIER_CREATE_ATTEMPTS = 8


class LocalReportStore:
    """Filesystem-backed report store. See module docstring for guarantees."""

    def __init__(
        self,
        root: Path,
        *,
        max_report_bytes: int = 2_000_000,
        max_dossier_bytes: int = 50_000_000,
        public_base_url: str = "",
    ) -> None:
        if max_report_bytes <= 0 or max_dossier_bytes <= 0:
            raise ValueError("Quotas must be positive integers.")
        if max_report_bytes > max_dossier_bytes:
            raise ValueError("max_report_bytes must not exceed max_dossier_bytes.")
        self._public_base_url = validate_report_base_url(public_base_url)
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        if root.is_symlink():
            raise StorageIntegrityError("Storage root must not be a symlink.")
        self._root = root.resolve(strict=True)
        self._max_report_bytes = max_report_bytes
        self._max_dossier_bytes = max_dossier_bytes
        self._locks_guard = threading.Lock()
        self._dossier_locks: dict[str, threading.RLock] = {}

    @property
    def root(self) -> Path:
        return self._root

    # -- ReportStorePort -----------------------------------------------

    async def initialize_dossier(
        self, identity: ExecutionIdentity, label: DossierLabel
    ) -> DossierId:
        return await asyncio.to_thread(self._initialize_dossier_sync, identity, label)

    async def write_report(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
        content: ReportContent,
    ) -> ReportSummary:
        summary = await asyncio.to_thread(
            self._write_report_sync, identity, dossier_id, path, content
        )
        return self._linked_summary(dossier_id, summary)

    async def read_report(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
    ) -> ReportContent:
        return await asyncio.to_thread(self._read_report_sync, identity, dossier_id, path)

    async def list_reports(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
    ) -> list[ReportSummary]:
        summaries = await asyncio.to_thread(self._list_reports_sync, identity, dossier_id)
        return [self._linked_summary(dossier_id, summary) for summary in summaries]

    def _linked_summary(self, dossier_id: DossierId, summary: ReportSummary) -> ReportSummary:
        return ReportSummary(
            summary.relative_path,
            summary.byte_size,
            local_report_url(self._public_base_url, str(dossier_id), summary.relative_path),
        )

    async def list_dossiers(self, identity: ExecutionIdentity) -> list[DossierSummary]:
        return await asyncio.to_thread(self._list_dossiers_sync, identity)

    def _list_dossiers_sync(self, identity: ExecutionIdentity) -> list[DossierSummary]:
        directory = self._dossiers_dir(identity)
        if not directory.is_dir():
            return []
        result = []
        for child in sorted(directory.iterdir()):
            if child.is_symlink() or not child.is_dir():
                continue
            try:
                dossier = DossierId(child.name)
                metadata_path = self._safe_join(child, _METADATA_FILE_NAME)
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                label = DossierLabel(metadata["label"])
            except (ValueError, OSError, KeyError, TypeError, DomainError):
                continue
            timestamp = metadata.get("created_at")
            created_at = None
            if type(timestamp) in (int, float):
                with contextlib.suppress(ValueError, OverflowError, OSError):
                    created_at = datetime.fromtimestamp(timestamp, UTC)
            result.append(DossierSummary(str(dossier), str(label), created_at))
        return result

    def _initialize_dossier_sync(
        self, identity: ExecutionIdentity, label: DossierLabel
    ) -> DossierId:
        dossiers_dir = self._dossiers_dir(identity)
        dossiers_dir.mkdir(parents=True, exist_ok=True)
        for _ in range(_MAX_DOSSIER_CREATE_ATTEMPTS):
            dossier_id = DossierId.generate()
            dossier_dir = self._safe_join(dossiers_dir, dossier_id.value)
            try:
                dossier_dir.mkdir(parents=False, exist_ok=False)
            except FileExistsError:
                continue
            for area in ALLOWED_REPORT_AREAS:
                (dossier_dir / area).mkdir(parents=False, exist_ok=True)
            metadata = {"label": str(label), "created_at": time.time()}
            self._atomic_write_bytes(
                dossier_dir / _METADATA_FILE_NAME,
                json.dumps(metadata, ensure_ascii=True).encode("utf-8"),
            )
            return dossier_id
        raise StorageIntegrityError("Could not allocate a unique dossier id.")

    def _write_report_sync(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
        content: ReportContent,
    ) -> ReportSummary:
        report_bytes = content.text.encode("utf-8")
        if len(report_bytes) > self._max_report_bytes:
            raise ReportQuotaExceededError(
                f"Report exceeds the maximum allowed size of {self._max_report_bytes} bytes."
            )
        dossier_dir = self._existing_dossier_dir(identity, dossier_id)
        target = self._safe_join(dossier_dir, *path.segments)
        lock = self._lock_for(identity, dossier_id)
        with lock:
            previous_size = (
                target.stat().st_size if target.exists() and not target.is_symlink() else 0
            )
            current_total = self._dossier_size_bytes(dossier_dir)
            projected_total = current_total - previous_size + len(report_bytes)
            if projected_total > self._max_dossier_bytes:
                raise ReportQuotaExceededError(
                    f"Writing this report would exceed the dossier quota of "
                    f"{self._max_dossier_bytes} bytes."
                )
            self._atomic_write_bytes(target, report_bytes)
        return ReportSummary(relative_path=path.value, byte_size=len(report_bytes))

    def _read_report_sync(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
    ) -> ReportContent:
        dossier_dir = self._existing_dossier_dir(identity, dossier_id)
        target = self._safe_join(dossier_dir, *path.segments)
        if target.is_symlink() or not target.is_file():
            raise ReportNotFoundError(f"Report not found: {path.value!r}")
        return ReportContent(target.read_bytes().decode("utf-8"))

    def _list_reports_sync(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
    ) -> list[ReportSummary]:
        dossier_dir = self._existing_dossier_dir(identity, dossier_id)
        summaries: list[ReportSummary] = []
        for area in sorted(ALLOWED_REPORT_AREAS):
            area_dir = dossier_dir / area
            if area_dir.is_symlink() or not area_dir.is_dir():
                continue
            for file_path in sorted(_iter_markdown_files(area_dir)):
                relative = file_path.relative_to(dossier_dir).as_posix()
                summaries.append(
                    ReportSummary(relative_path=relative, byte_size=file_path.stat().st_size)
                )
        return summaries

    # -- internals -------------------------------------------------------

    def _identities_root(self) -> Path:
        return self._root / _IDENTITIES_DIR_NAME

    def _identity_dir(self, identity: ExecutionIdentity) -> Path:
        return self._safe_join(self._identities_root(), identity.hashed_key)

    def _dossiers_dir(self, identity: ExecutionIdentity) -> Path:
        return self._safe_join(self._identity_dir(identity), _DOSSIERS_DIR_NAME)

    def _existing_dossier_dir(self, identity: ExecutionIdentity, dossier_id: DossierId) -> Path:
        dossiers_dir = self._dossiers_dir(identity)
        dossier_dir = self._safe_join(dossiers_dir, dossier_id.value)
        metadata_path = dossier_dir / _METADATA_FILE_NAME
        if dossier_dir.is_symlink() or not dossier_dir.is_dir() or not metadata_path.is_file():
            raise DossierNotFoundError(f"Dossier not found: {dossier_id.value!r}")
        return dossier_dir

    def _lock_for(self, identity: ExecutionIdentity, dossier_id: DossierId) -> threading.RLock:
        key = f"{identity.hashed_key}:{dossier_id.value}"
        with self._locks_guard:
            lock = self._dossier_locks.get(key)
            if lock is None:
                lock = threading.RLock()
                self._dossier_locks[key] = lock
            return lock

    def _safe_join(self, base: Path, *segments: str) -> Path:
        """Join ``segments`` onto ``base`` while staying inside ``self._root``.

        Rejects traversal segments, any symlink found along an already
        existing ancestor (including the final component), and any resolved
        path that escapes the storage root.
        """
        candidate = base
        probe = base
        for segment in segments:
            if not segment or segment in (".", ".."):
                raise StorageIntegrityError(f"Invalid path segment: {segment!r}")
            candidate = candidate / segment
            probe = probe / segment
            if probe.exists() and probe.is_symlink():
                raise StorageIntegrityError(f"Symlinks are not allowed in storage paths: {probe}")
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self._root)
        except ValueError as exc:
            raise StorageIntegrityError("Resolved path escapes the storage root.") from exc
        return candidate

    def _atomic_write_bytes(self, target: Path, data: bytes) -> None:
        if target.exists() and target.is_symlink():
            raise StorageIntegrityError(f"Refusing to write through a symlink: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    def _dossier_size_bytes(self, dossier_dir: Path) -> int:
        total = 0
        for dirpath, dirnames, filenames in os.walk(dossier_dir, followlinks=False):
            dirnames[:] = [
                name for name in dirnames if not os.path.islink(os.path.join(dirpath, name))
            ]
            for name in filenames:
                if Path(dirpath) == dossier_dir and name == _METADATA_FILE_NAME:
                    continue
                file_path = Path(dirpath) / name
                if file_path.is_symlink():
                    continue
                total += file_path.stat().st_size
        return total


def _iter_markdown_files(area_dir: Path):
    for dirpath, dirnames, filenames in os.walk(area_dir, followlinks=False):
        dirnames[:] = [name for name in dirnames if not os.path.islink(os.path.join(dirpath, name))]
        for name in filenames:
            if name.lower().endswith(".md"):
                file_path = Path(dirpath) / name
                if not file_path.is_symlink():
                    yield file_path
