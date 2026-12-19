"""Confluence-backed report store for a single managed writer instance."""

from __future__ import annotations

import asyncio
import hashlib
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from ...domain.dossier import DossierId, DossierLabel, DossierSummary, RelativeReportPath
from ...domain.errors import (
    DomainError,
    DossierNotFoundError,
    ReportNotFoundError,
    ReportQuotaExceededError,
    StorageConflictError,
    StorageIntegrityError,
    StorageUnavailableError,
)
from ...domain.execution import ExecutionIdentity
from ...domain.report import ReportContent, ReportSummary
from .atlassian_mcp import AtlassianMCPClient
from .confluence_codec import decode_page, encode_page, peek_metadata
from .report_urls import validate_page_url, validate_report_base_url


class ConfluenceReportStore:
    def __init__(
        self,
        client: AtlassianMCPClient,
        space_key: str,
        parent_page_id: str,
        *,
        max_report_bytes: int = 1_000_000,
        max_dossier_bytes: int = 10_000_000,
        base_url: str = "",
    ) -> None:
        if not 0 < max_report_bytes <= max_dossier_bytes:
            raise ValueError("Report and dossier quotas must be positive and consistent.")
        self._client = client
        self._space = space_key
        self._root = parent_page_id
        self._max_report = max_report_bytes
        self._max_dossier = max_dossier_bytes
        self._base_url = validate_report_base_url(base_url)
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    async def connect(self) -> None:
        await self._client.connect()
        try:
            await self._get_page(page_id=self._root)
        except BaseException:
            await self._client.close()
            raise

    async def close(self) -> None:
        try:
            await self._client.close()
        finally:
            self._locks.clear()

    @staticmethod
    def _short_id(*parts: str) -> str:
        """A short, deterministic identifier derived from ``parts``.

        Used only to make titles unique within the space; it is never treated
        as the sole proof of identity — owner/id/path are always re-verified
        from the page's managed metadata after a title-based lookup.
        """
        digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
        return digest[:10]

    @classmethod
    def _dossier_title(cls, label: str, created_at: datetime, dossier: DossierId) -> str:
        """Readable dossier title: ``Company — date UTC — short id``."""
        readable_label = " ".join(label.split()) or "Untitled dossier"
        date = created_at.astimezone(UTC).date().isoformat()
        return f"{readable_label} — {date} UTC — {cls._short_id(str(dossier))}"

    @classmethod
    def _dossier_title_suffix(cls, dossier: DossierId) -> str:
        """The deterministic, label-independent suffix every dossier title ends with."""
        return f" — {cls._short_id(str(dossier))}"

    @staticmethod
    def _legacy_dossier_title(identity: ExecutionIdentity, dossier: DossierId) -> str:
        """Previous technical dossier title, kept only to locate pre-migration pages."""
        return f"MAF dossier {identity.hashed_key} {dossier}"

    @classmethod
    def _report_title(cls, dossier: DossierId, path: RelativeReportPath) -> str:
        """Readable report title: the file name plus a short deterministic id."""
        return f"{path.segments[-1]} — {cls._short_id(str(dossier), path.value)}"

    @staticmethod
    def _legacy_report_title(dossier: DossierId, path: RelativeReportPath) -> str:
        """Previous technical report title, kept only to locate pre-migration pages."""
        key = hashlib.sha256(path.value.encode("utf-8")).hexdigest()
        return f"MAF report {dossier} {key}"

    @classmethod
    def _report_titles(cls, dossier: DossierId, path: RelativeReportPath) -> tuple[str, str]:
        return (cls._report_title(dossier, path), cls._legacy_report_title(dossier, path))

    async def _get_page(self, **arguments: Any) -> dict[str, Any] | None:
        result = await self._client.call(
            "confluence_get_page", include_metadata=True, convert_to_markdown=False, **arguments
        )
        if result is None:
            if "page_id" in arguments:
                raise StorageUnavailableError("Confluence page is unavailable.")
            return None
        page = result.get("metadata", result) if isinstance(result, dict) else None
        space = page.get("space") if isinstance(page, dict) else None
        if (
            not isinstance(page, dict)
            or not isinstance(page.get("id"), str)
            or not page["id"].isdigit()
            or not isinstance(space, dict)
            or space.get("key") != self._space
            or not isinstance(page.get("title"), str)
        ):
            raise StorageIntegrityError("Confluence page metadata is invalid or outside the space.")
        ancestors = page.get("ancestors", [])
        if not isinstance(ancestors, list) or any(not isinstance(a, dict) for a in ancestors):
            raise StorageIntegrityError("Invalid Confluence ancestors.")
        if "title" in arguments and page["title"] != arguments["title"]:
            raise StorageIntegrityError("Confluence returned a different page title.")
        if "page_id" in arguments and page["id"] != arguments["page_id"]:
            raise StorageIntegrityError("Confluence returned a different page id.")
        return page

    def _page_url(self, page: dict[str, Any]) -> str:
        """A safe absolute URL for ``page``, or ``""`` if none can be derived.

        Prefers the page's own ``_links`` metadata (as surfaced by MCP), only
        accepting an absolute, credential-free HTTP(S) URL. Falls back to the
        configured Confluence base URL plus the page's relative ``webui``
        path when the MCP metadata lacks a usable absolute link.
        """
        links = page.get("_links")
        links = links if isinstance(links, dict) else {}
        for candidate in (page.get("url"), links.get("webui"), links.get("self")):
            if not isinstance(candidate, str) or "/rest/" in candidate or "/api/" in candidate:
                continue
            try:
                if validated := validate_page_url(candidate):
                    return validated
            except ValueError:
                pass
        base = self._base_url
        if not base and isinstance(links.get("base"), str):
            with suppress(ValueError):
                base = validate_report_base_url(links["base"])
        if not base:
            return ""
        webui = links.get("webui")
        if isinstance(webui, str) and webui.startswith("/") and not webui.startswith("//"):
            try:
                return validate_page_url(f"{base}{webui}")
            except ValueError:
                pass
        return validate_page_url(f"{base}/pages/viewpage.action?pageId={page['id']}")

    async def _children(self, parent_id: str) -> list[dict[str, Any]]:
        start = 0
        pages: list[dict[str, Any]] = []
        seen: set[str] = set()
        while True:
            response = await self._client.call(
                "confluence_get_page_children",
                parent_id=parent_id,
                start=start,
                limit=50,
                include_content=False,
            )
            batch = response.get("results") if isinstance(response, dict) else response
            if not isinstance(batch, list) or len(batch) > 50:
                raise StorageIntegrityError("Invalid Confluence child listing.")
            if isinstance(response, dict) and response.get("parent_id", parent_id) != parent_id:
                raise StorageIntegrityError("Confluence returned a different parent listing.")
            for page in batch:
                if (
                    not isinstance(page, dict)
                    or not isinstance(page.get("id"), str)
                    or not page["id"].isdigit()
                    or page["id"] in seen
                    or not isinstance(page.get("title"), str)
                ):
                    raise StorageIntegrityError("Invalid or repeated Confluence child page.")
                seen.add(page["id"])
                pages.append(page)
            if len(batch) < 50:
                return pages
            start += len(batch)

    async def _check_parent(self, page: dict[str, Any], parent_id: str) -> None:
        ancestors = page.get("ancestors", [])
        if ancestors and str(ancestors[-1].get("id")) != parent_id:
            raise StorageIntegrityError("Managed page was moved outside its dossier.")
        matches = [
            child for child in await self._children(parent_id) if child["title"] == page["title"]
        ]
        if len(matches) != 1 or matches[0]["id"] != page["id"]:
            raise StorageIntegrityError("Managed page is outside the hierarchy or duplicated.")

    @staticmethod
    def _decode(page: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        content = page.get("content", {})
        if not isinstance(content, dict) or not isinstance(content.get("value"), str):
            raise StorageIntegrityError("Confluence did not return raw managed storage.")
        if content.get("format") not in {"html", "storage", "xhtml"}:
            raise StorageIntegrityError("Confluence did not return storage XHTML.")
        return decode_page(content["value"])

    @staticmethod
    def _validate_dossier_fields(data: dict[str, Any]) -> tuple[str, datetime]:
        """Validate and return ``(label, created_at)`` from decoded dossier metadata."""
        try:
            label = DossierLabel(data["label"])
            created = datetime.fromisoformat(data["created_at"])
            if created.tzinfo is None:
                raise ValueError
        except (DomainError, KeyError, TypeError, ValueError) as exc:
            raise StorageIntegrityError("Invalid managed dossier metadata.") from exc
        return str(label), created

    def _expected_dossier_titles(
        self, identity: ExecutionIdentity, dossier: DossierId, label: str, created_at: datetime
    ) -> tuple[str, str]:
        return (
            self._dossier_title(label, created_at, dossier),
            self._legacy_dossier_title(identity, dossier),
        )

    async def _scan_root_dossiers(
        self, identity: ExecutionIdentity
    ) -> list[tuple[dict[str, Any], dict[str, Any], DossierSummary]]:
        """Scan root children for this caller's dossiers via managed metadata.

        Titles no longer carry identity, so discovery must inspect metadata
        rather than filter by a title prefix. Pages that fail to decode, or
        that decode but belong to a different owner/kind, are foreign content
        and are silently skipped; pages that *do* claim to be one of this
        owner's dossiers must still pass every integrity check below. Returns
        ``(page, metadata, summary)`` tuples.
        """
        matches: list[tuple[dict[str, Any], dict[str, Any], DossierSummary]] = []
        for child in await self._children(self._root):
            page = await self._get_page(page_id=child["id"])
            if page is None:
                raise StorageIntegrityError("A managed dossier disappeared during listing.")
            content = page.get("content", {})
            storage = content.get("value") if isinstance(content, dict) else None
            peeked = peek_metadata(storage) if isinstance(storage, str) else None
            if (
                peeked is None
                or peeked.get("kind") != "dossier"
                or peeked.get("owner") != identity.hashed_key
            ):
                continue
            data, _ = self._decode(page)
            if not isinstance(data.get("dossier_id"), str):
                raise StorageIntegrityError("Invalid managed dossier metadata.")
            label, created_at = self._validate_dossier_fields(data)
            expected = self._expected_dossier_titles(
                identity, DossierId(data["dossier_id"]), label, created_at
            )
            if page["title"] not in expected:
                raise StorageIntegrityError("Managed dossier title does not match its metadata.")
            matches.append((page, data, DossierSummary(data["dossier_id"], label, created_at)))
        return matches

    async def _dossier(
        self, identity: ExecutionIdentity, dossier: DossierId, *, migrate: bool = False
    ) -> dict[str, Any]:
        matches = [
            (page, data)
            for page, data, _ in await self._scan_root_dossiers(identity)
            if data["dossier_id"] == str(dossier)
        ]
        if not matches:
            raise DossierNotFoundError("Dossier not found for the current caller.")
        if len(matches) > 1:
            raise StorageIntegrityError("Duplicate managed dossier metadata.")
        page, data = matches[0]
        await self._check_parent(page, self._root)
        readable_title = self._dossier_title(
            data["label"], datetime.fromisoformat(data["created_at"]), dossier
        )
        if migrate and page["title"] != readable_title:
            page = await self._persist(
                readable_title,
                self._root,
                encode_page(dict(data)),
                page["id"],
            )
        return page

    async def initialize_dossier(
        self, identity: ExecutionIdentity, label: DossierLabel
    ) -> DossierId:
        await self._get_page(page_id=self._root)
        dossier = DossierId.generate()
        created_at = datetime.now(UTC)
        title = self._dossier_title(str(label), created_at, dossier)
        metadata = {
            "kind": "dossier",
            "owner": identity.hashed_key,
            "dossier_id": str(dossier),
            "label": str(label),
            "created_at": created_at.isoformat(),
        }
        await self._persist(title, self._root, encode_page(metadata))
        await self._dossier(identity, dossier)
        return dossier

    async def list_dossiers(self, identity: ExecutionIdentity) -> list[DossierSummary]:
        await self._get_page(page_id=self._root)
        seen: set[str] = set()
        result = []
        for _page, _data, summary in await self._scan_root_dossiers(identity):
            dossier_id = summary.dossier_id
            if dossier_id in seen:
                raise StorageIntegrityError("Duplicate managed dossier metadata.")
            seen.add(dossier_id)
            result.append(summary)
        return sorted(result, key=lambda d: d.dossier_id)

    def _decode_report(
        self,
        identity: ExecutionIdentity,
        dossier: DossierId,
        page: dict[str, Any],
    ) -> tuple[RelativeReportPath, str]:
        data, markdown = self._decode(page)
        try:
            path = RelativeReportPath.parse(data.get("relative_path", ""))
        except DomainError as exc:
            raise StorageIntegrityError("Invalid managed report path.") from exc
        if (
            data.get("kind") != "report"
            or data.get("owner") != identity.hashed_key
            or data.get("dossier_id") != str(dossier)
            or markdown is None
            or page["title"] not in self._report_titles(dossier, path)
        ):
            raise StorageIntegrityError("Invalid managed report metadata.")
        return path, markdown

    async def _reports(
        self,
        identity: ExecutionIdentity,
        dossier: DossierId,
        parent: dict[str, Any],
    ) -> dict[str, tuple[dict[str, Any], str]]:
        """Scan the dossier's children for this caller's managed reports.

        Titles are only used to make report pages unique and human readable;
        discovery inspects the decoded metadata of every child instead of
        filtering by a title prefix, so both current (readable) and legacy
        (pre-migration) report titles are found. Foreign content is skipped;
        matching managed metadata requires strict source integrity validation.
        """
        reports: dict[str, tuple[dict[str, Any], str]] = {}
        for child in await self._children(parent["id"]):
            page = await self._get_page(page_id=child["id"])
            if page is None:
                raise StorageIntegrityError("A managed report disappeared during listing.")
            content = page.get("content", {})
            storage = content.get("value") if isinstance(content, dict) else None
            peeked = peek_metadata(storage) if isinstance(storage, str) else None
            if (
                peeked is None
                or peeked.get("kind") != "report"
                or peeked.get("owner") != identity.hashed_key
                or peeked.get("dossier_id") != str(dossier)
            ):
                continue
            path, markdown = self._decode_report(identity, dossier, page)
            if path.value in reports:
                raise StorageIntegrityError("Duplicate managed report metadata.")
            ancestors = page.get("ancestors", [])
            if ancestors and str(ancestors[-1].get("id")) != parent["id"]:
                raise StorageIntegrityError("Report is outside the selected dossier.")
            reports[path.value] = (page, markdown)
        return reports

    async def list_reports(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
    ) -> list[ReportSummary]:
        parent = await self._dossier(identity, dossier_id)
        reports = await self._reports(identity, dossier_id, parent)
        return [
            ReportSummary(path, len(text.encode("utf-8")), self._page_url(page))
            for path, (page, text) in sorted(reports.items())
        ]

    async def read_report(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
    ) -> ReportContent:
        parent = await self._dossier(identity, dossier_id)
        reports = await self._reports(identity, dossier_id, parent)
        entry = reports.get(path.value)
        if entry is None:
            raise ReportNotFoundError("Report not found inside the selected dossier.")
        page, markdown = entry
        await self._check_parent(page, parent["id"])
        return ReportContent(markdown)

    async def write_report(
        self,
        identity: ExecutionIdentity,
        dossier_id: DossierId,
        path: RelativeReportPath,
        content: ReportContent,
    ) -> ReportSummary:
        size = len(content.text.encode("utf-8"))
        if size > self._max_report:
            raise ReportQuotaExceededError("Report exceeds the configured byte quota.")
        key = (identity.hashed_key, str(dossier_id))
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            parent = await self._dossier(identity, dossier_id, migrate=True)
            reports = await self._reports(identity, dossier_id, parent)
            total = (
                sum(
                    len(text.encode("utf-8")) for p, (_, text) in reports.items() if p != path.value
                )
                + size
            )
            if total > self._max_dossier:
                raise ReportQuotaExceededError(
                    "Writing this report exceeds the dossier byte quota."
                )
            existing = reports.get(path.value)
            metadata = {
                "kind": "report",
                "owner": identity.hashed_key,
                "dossier_id": str(dossier_id),
                "relative_path": path.value,
            }
            final_page = await self._persist(
                self._report_title(dossier_id, path),
                parent["id"],
                encode_page(metadata, content.text),
                existing[0]["id"] if existing else None,
            )
        return ReportSummary(path.value, size, self._page_url(final_page))

    async def _persist(
        self,
        title: str,
        parent_id: str,
        storage: str,
        page_id: str | None = None,
    ) -> dict[str, Any]:
        desired = decode_page(storage)
        try:
            if page_id is None:
                await self._client.call(
                    "confluence_create_page",
                    space_key=self._space,
                    title=title,
                    content=storage,
                    parent_id=parent_id,
                    content_format="storage",
                )
            else:
                await self._client.call(
                    "confluence_update_page",
                    page_id=page_id,
                    title=title,
                    content=storage,
                    content_format="storage",
                )
        except StorageUnavailableError:
            # A lost response must be reconciled, not followed by a blind duplicate mutation.
            page = await self._get_page(title=title, space_key=self._space)
            if page is None or self._decode(page) != desired:
                raise StorageUnavailableError(
                    "Confluence write outcome could not be verified."
                ) from None
        page = await self._get_page(title=title, space_key=self._space)
        if page is None or self._decode(page) != desired or (page_id and page["id"] != page_id):
            raise StorageConflictError("Confluence write did not persist the requested report.")
        await self._check_parent(page, parent_id)
        return page
