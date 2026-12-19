"""Tests for the report store factory/lifecycle, legacy migration, title
collisions, foreign-page isolation and Confluence page URLs."""

from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from maf_due_diligence_agent.application.service import ReportService
from maf_due_diligence_agent.bootstrap.report_store import (
    create_report_store,
    report_store_lifespan,
)
from maf_due_diligence_agent.domain.errors import StorageIntegrityError
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.config.settings import Settings
from maf_due_diligence_agent.infrastructure.storage.confluence_store import ConfluenceReportStore
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore


class FakeAtlassian:
    def __init__(self):
        self.pages = {"1": {"id": "1", "title": "Dossiers", "space": {"key": "BANK"}}}
        self.parents = {}
        self.calls = []
        self.connected = False

    async def connect(self):
        self.connected = True

    async def close(self):
        self.connected = False

    async def call(self, name, **arguments):
        self.calls.append((name, arguments))
        await asyncio.sleep(0)
        if name == "confluence_get_page":
            page = self.pages.get(arguments.get("page_id"))
            if "title" in arguments:
                page = next(
                    (p for p in self.pages.values() if p["title"] == arguments["title"]), None
                )
            return {"metadata": deepcopy(page)} if page else None
        if name == "confluence_get_page_children":
            pages = [
                p
                for key, p in self.pages.items()
                if self.parents.get(key) == arguments["parent_id"]
            ]
            start, limit = arguments["start"], arguments["limit"]
            return {
                "parent_id": arguments["parent_id"],
                "results": deepcopy(pages[start : start + limit]),
            }
        if name == "confluence_create_page":
            page_id = str(len(self.pages) + 1)
            parent = arguments["parent_id"]
            self.parents[page_id] = parent
            self.pages[page_id] = {
                "id": page_id,
                "space": {"key": arguments["space_key"]},
                "ancestors": [{"id": parent}],
            }
        elif name == "confluence_update_page":
            page_id = arguments["page_id"]
        else:
            raise AssertionError(name)
        self.pages[page_id].update(
            title=arguments["title"],
            content={"value": arguments["content"], "format": "html"},
        )
        return {"id": page_id}

    def add_foreign_page(self, page_id: str, parent_id: str, title: str, content_value: str):
        self.parents[page_id] = parent_id
        self.pages[page_id] = {
            "id": page_id,
            "title": title,
            "space": {"key": "BANK"},
            "ancestors": [{"id": parent_id}],
            "content": {"value": content_value, "format": "storage"},
        }


def identity(subject="alice", issuer="https://issuer.test"):
    return ExecutionIdentity(issuer, subject)


def service(client=None, **quotas):
    client = client or FakeAtlassian()
    return ReportService(ConfluenceReportStore(client, "BANK", "1", **quotas)), client


# -- Factory / lifecycle -------------------------------------------------


def test_factory_builds_local_store_from_local_settings(tmp_path):
    settings = Settings(
        _env_file=None,
        report_store="local",
        reports_root=tmp_path / "reports",
        public_base_url="https://agent.example.test",
        auth_enabled=False,
        skills_enabled=False,
    )
    store = create_report_store(settings)
    assert isinstance(store, LocalReportStore)


def test_factory_builds_confluence_store_with_base_url(monkeypatch):
    settings = Settings(
        _env_file=None,
        report_store="confluence",
        confluence_mcp_url="https://storage.example.test/mcp",
        confluence_space_key="BANK",
        confluence_parent_page_id="1",
        confluence_base_url="https://bank.atlassian.net/wiki",
        auth_enabled=False,
        skills_enabled=False,
    )
    store = create_report_store(settings)
    assert isinstance(store, ConfluenceReportStore)
    assert store._base_url == "https://bank.atlassian.net/wiki"


async def test_lifespan_connects_and_closes_confluence_store():
    client = FakeAtlassian()
    store = ConfluenceReportStore(client, "BANK", "1")
    async with report_store_lifespan(store):
        assert client.connected is True
    assert client.connected is False


async def test_lifespan_is_a_noop_for_local_store(tmp_path):
    store = LocalReportStore(tmp_path)
    async with report_store_lifespan(store):
        pass  # must not raise even though LocalReportStore has no connect/close


# -- Dossier title readability and legacy migration ----------------------


async def test_dossier_title_is_readable_company_date_and_short_id():
    reports, client = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Acme Corp")).dossier_id
    page = next(p for p in client.pages.values() if p.get("title", "").startswith("Acme Corp"))
    title = page["title"]
    assert title.startswith("Acme Corp — ")
    assert " UTC — " in title
    # Deterministic short id suffix derived only from the dossier id.
    suffix = ConfluenceReportStore._dossier_title_suffix(
        __import__("maf_due_diligence_agent.domain.dossier", fromlist=["DossierId"]).DossierId(
            dossier
        )
    )
    assert title.endswith(suffix)


async def test_report_title_is_readable_filename_plus_short_id():
    reports, client = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Acme")).dossier_id
        await reports.write_report(dossier, "deliverables/final report.md", "# Final")
    page = next(
        p for p in client.pages.values() if p.get("title", "").startswith("final report.md")
    )
    assert page["title"].startswith("final report.md — ")


async def test_legacy_dossier_page_is_discovered_and_migrated_on_next_write():
    """A pre-migration dossier (old technical title) must still resolve, and a
    write against it must rename it in place to the new readable title while
    keeping the original Confluence page id — no duplicate page is created."""
    client = FakeAtlassian()
    reports, _ = service(client)
    user = identity()
    with execution_scope(user):
        dossier = (await reports.initialize_dossier("Legacy Co")).dossier_id

    # Simulate a pre-migration page: same metadata, but the old technical title.
    page_id = next(pid for pid, p in client.pages.items() if p["id"] != "1")
    legacy_title = ConfluenceReportStore._legacy_dossier_title(
        user,
        __import__("maf_due_diligence_agent.domain.dossier", fromlist=["DossierId"]).DossierId(
            dossier
        ),
    )
    client.pages[page_id]["title"] = legacy_title

    with execution_scope(user):
        # Discovery via metadata scan still finds it under its legacy title.
        listing = await reports.list_dossiers()
        (entry,) = listing.dossiers
        assert entry["dossier_id"] == dossier and entry["label"] == "Legacy Co"
        assert entry["created_at"]
        await reports.list_reports(dossier)
        assert client.pages[page_id]["title"] == legacy_title
        # A write migrates it in place.
        await reports.write_report(dossier, "deliverables/a.md", "content")
    assert len(client.pages) == 3  # root + dossier + report, no duplicate dossier page
    assert client.pages[page_id]["id"] == page_id
    assert client.pages[page_id]["title"].startswith("Legacy Co — ")


async def test_legacy_report_page_is_discovered_and_migrated_on_next_write():
    client = FakeAtlassian()
    reports, _ = service(client)
    user = identity()
    with execution_scope(user):
        dossier = (await reports.initialize_dossier("Co")).dossier_id
        await reports.write_report(dossier, "deliverables/a.md", "one")
    report_page_id = next(
        pid for pid, p in client.pages.items() if p["id"] not in {"1"} and "deliverables" in str(p)
    )
    from maf_due_diligence_agent.domain.dossier import DossierId, RelativeReportPath

    legacy_title = ConfluenceReportStore._legacy_report_title(
        DossierId(dossier), RelativeReportPath.parse("deliverables/a.md")
    )
    client.pages[report_page_id]["title"] = legacy_title

    with execution_scope(user):
        listing = await reports.list_reports(dossier)
        assert listing.reports[0].relative_path == "deliverables/a.md"
        await reports.write_report(dossier, "deliverables/a.md", "two")
    assert client.pages[report_page_id]["title"].startswith("a.md — ")
    assert len(client.pages) == 3


# -- Readable title collisions fail closed --------------------------------


async def test_readable_dossier_title_collision_from_foreign_page_fails_closed():
    """If a page in the managed hierarchy already carries the exact readable
    title the store is about to use/expect, and it does not decode as our own
    dossier, integrity checks must fail closed rather than silently merge or
    overwrite it."""
    client = FakeAtlassian()
    reports, _ = service(client)
    user = identity()
    with execution_scope(user):
        dossier = (await reports.initialize_dossier("Collider")).dossier_id
    page_id = next(pid for pid, p in client.pages.items() if p["id"] != "1")
    expected_title = client.pages[page_id]["title"]

    # Foreign page squatting on the exact same readable title but with unrelated content.
    client.add_foreign_page("99", "1", expected_title, "<p>unmanaged foreign content</p>")

    with execution_scope(user), pytest.raises(StorageIntegrityError):
        await reports.write_report(dossier, "deliverables/a.md", "x")


# -- Foreign page isolation ------------------------------------------------


async def test_foreign_pages_in_hierarchy_are_ignored_not_merged():
    client = FakeAtlassian()
    reports, _ = service(client)
    user = identity()
    with execution_scope(user):
        dossier = (await reports.initialize_dossier("Mine")).dossier_id
        await reports.write_report(dossier, "deliverables/a.md", "mine")
        parent_id = next(pid for pid, p in client.pages.items() if p["id"] != "1")

        # Foreign pages under the root and under the dossier that do not decode as
        # ours (wrong owner, wrong kind, or unmanaged content) must be ignored.
        client.add_foreign_page("50", "1", "Unrelated page", "<p>not ours</p>")
        client.add_foreign_page(
            "51",
            parent_id,
            "Another team's note",
            "<p>also not ours</p>",
        )

        listing = await reports.list_dossiers()
        (entry,) = listing.dossiers
        assert entry["dossier_id"] == dossier and entry["label"] == "Mine"
        reports_listing = await reports.list_reports(dossier)
        assert [r.relative_path for r in reports_listing.reports] == ["deliverables/a.md"]


# -- Report URLs ------------------------------------------------------------


async def test_confluence_report_url_prefers_mcp_self_link():
    client = FakeAtlassian()
    reports, _ = service(client)
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Co")).dossier_id
        orig_call = client.call

        async def call_with_links(name, **arguments):
            result = await orig_call(name, **arguments)
            if name == "confluence_create_page":
                client.pages[result["id"]]["_links"] = {
                    "self": f"https://bank.atlassian.net/wiki/pages/{result['id']}"
                }
            return result

        client.call = call_with_links
        result = await reports.write_report(dossier, "deliverables/a.md", "content")
        assert result.url == "https://bank.atlassian.net/wiki/pages/" + next(
            pid for pid, p in client.pages.items() if p.get("title", "").startswith("a.md")
        )


async def test_confluence_report_url_falls_back_to_base_url_and_webui():
    client = FakeAtlassian()
    store = ConfluenceReportStore(client, "BANK", "1", base_url="https://bank.atlassian.net/wiki")
    reports = ReportService(store)
    orig_call = client.call

    async def call_with_webui(name, **arguments):
        result = await orig_call(name, **arguments)
        if name == "confluence_create_page":
            client.pages[result["id"]]["_links"] = {"webui": "/spaces/BANK/pages/" + result["id"]}
        return result

    client.call = call_with_webui
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Co")).dossier_id
        result = await reports.write_report(dossier, "deliverables/a.md", "content")
    assert result.url.startswith("https://bank.atlassian.net/wiki/spaces/BANK/pages/")


async def test_confluence_report_url_is_empty_without_links_or_base_url():
    reports, _ = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Co")).dossier_id
        result = await reports.write_report(dossier, "deliverables/a.md", "content")
    assert result.url == ""


def test_local_store_uses_settings_public_base_url(tmp_path):
    settings = Settings(
        _env_file=None,
        report_store="local",
        reports_root=tmp_path,
        public_base_url="https://agent.example.test",
        auth_enabled=False,
        skills_enabled=False,
    )
    store = create_report_store(settings)
    assert isinstance(store, LocalReportStore)
    assert store._public_base_url == "https://agent.example.test"


@pytest.mark.parametrize(
    "metadata, expected",
    [
        (
            {"url": "https://bank.test/wiki/spaces/BANK/pages/42"},
            "https://bank.test/wiki/spaces/BANK/pages/42",
        ),
        (
            {"_links": {"self": "https://bank.test/wiki/rest/api/content/42"}},
            "https://bank.test/wiki/pages/viewpage.action?pageId=42",
        ),
        ({}, "https://bank.test/wiki/pages/viewpage.action?pageId=42"),
        (
            {"_links": {"webui": "https://bank.test/wiki/viewpage.action?pageId=42"}},
            "https://bank.test/wiki/viewpage.action?pageId=42",
        ),
    ],
)
def test_confluence_page_url_handles_mcp_metadata_and_page_id_fallback(metadata, expected):
    store = ConfluenceReportStore(FakeAtlassian(), "BANK", "1", base_url="https://bank.test/wiki")
    assert store._page_url({"id": "42", **metadata}) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@bank.test/wiki",
        "https://bank.test/wiki?token=secret",
        "https://bank.test/wiki/<unsafe>",
    ],
)
def test_confluence_unsafe_page_url_is_not_exposed(url):
    store = ConfluenceReportStore(FakeAtlassian(), "BANK", "1")
    assert store._page_url({"id": "42", "url": url}) == ""


def test_confluence_url_uses_mcp_site_base():
    store = ConfluenceReportStore(FakeAtlassian(), "BANK", "1")
    assert (
        store._page_url(
            {
                "id": "42",
                "_links": {"base": "https://bank.test/wiki", "webui": "/spaces/BANK/pages/42"},
            }
        )
        == "https://bank.test/wiki/spaces/BANK/pages/42"
    )


@pytest.mark.parametrize("corruption", ["missing", "duplicate"])
@pytest.mark.parametrize("markdown", ["", "content"])
async def test_owned_report_source_corruption_never_disappears_from_listing(corruption, markdown):
    client = FakeAtlassian()
    reports, _ = service(client)
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Co")).dossier_id
        await reports.write_report(dossier, "deliverables/a.md", markdown)
        page = next(p for p in client.pages.values() if p.get("title", "").startswith("a.md"))
        content = page["content"]["value"]
        if corruption == "missing":
            page["content"]["value"] = content.replace("MAF Markdown source v1", "missing source")
        else:
            start = content.index('<ac:structured-macro ac:name="code"')
            end = content.index("</ac:structured-macro>", start) + len("</ac:structured-macro>")
            page["content"]["value"] += content[start:end]
        with pytest.raises(StorageIntegrityError):
            await reports.list_reports(dossier)
