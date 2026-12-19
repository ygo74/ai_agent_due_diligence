from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from maf_due_diligence_agent.application.service import ReportService
from maf_due_diligence_agent.domain.errors import (
    DossierNotFoundError,
    MissingExecutionIdentityError,
    ReportQuotaExceededError,
    StorageIntegrityError,
    StorageUnavailableError,
)
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.storage.confluence_codec import decode_page, encode_page
from maf_due_diligence_agent.infrastructure.storage.confluence_store import ConfluenceReportStore


class FakeAtlassian:
    def __init__(self):
        self.pages = {"1": {"id": "1", "title": "Dossiers", "space": {"key": "BANK"}}}
        self.parents = {}
        self.calls = []
        self.fail_after_write = False
        self.fail_before_write = False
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
        if self.fail_before_write:
            raise StorageUnavailableError("synthetic failure")
        if name == "confluence_create_page":
            if any(p["title"] == arguments["title"] for p in self.pages.values()):
                raise StorageUnavailableError("synthetic duplicate")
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
        if self.fail_after_write:
            raise StorageUnavailableError("synthetic lost response")
        return {"id": page_id}


def identity(subject="alice", issuer="https://issuer.test"):
    return ExecutionIdentity(issuer, subject)


def service(client=None, **quotas):
    client = client or FakeAtlassian()
    return ReportService(ConfluenceReportStore(client, "BANK", "1", **quotas)), client


@pytest.mark.parametrize(
    "markdown",
    [
        "",
        "# Évaluation 🏦\r\n\r\nDéclaration <script>x</script> & données\r\n",
        "| A | B |\n|---|---|\n| x | y |\n\n```python\nprint(']]>')\n```\n",
        "![not fetched](https://example.test/tracking.png)\n[bad](javascript:alert(1))\n",
        "Line\rnext\n",
        "\n\n\n",
    ],
)
def test_codec_round_trips_exact_markdown_and_safe_rendering(markdown):
    storage = encode_page({"kind": "report", "relative_path": "deliverables/a.md"}, markdown)
    metadata, source = decode_page(storage)
    assert source == markdown
    assert metadata["byte_size"] == len(markdown.encode())
    rendering = storage.split("<ac:structured-macro", 1)[0]
    assert "<script>" not in rendering
    assert "<img" not in rendering
    assert '<a href="javascript:' not in rendering


def test_codec_rejects_corruption_and_xml_entities():
    storage = encode_page({"kind": "report"}, "hello")
    with pytest.raises(StorageIntegrityError):
        decode_page(storage.replace('"byte_size": 5', '"byte_size": 6'))
    with pytest.raises(StorageIntegrityError):
        decode_page('<!DOCTYPE x [<!ENTITY x "secret">]>' + storage)
    with pytest.raises(StorageIntegrityError):
        decode_page("<p>unmanaged page</p>")


async def test_confluence_persists_updates_and_resumes_after_service_recreation():
    reports, client = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("Supplier review")).dossier_id
        await reports.write_report(dossier, "raw_findings/intake.md", "# Intake\r\n")
        await reports.write_report(dossier, "deliverables/summary.md", "# Original")
        await reports.write_report(dossier, "deliverables/summary.md", "# Updated 🏦")
        assert len(client.pages) == 4
        recreated, _ = service(client)
        listing = await recreated.list_dossiers()
        metadata, _ = decode_page(client.pages["2"]["content"]["value"])
        assert listing.dossiers == (
            {
                "dossier_id": dossier,
                "label": "Supplier review",
                "created_at": metadata["created_at"],
            },
        )
        artifacts = await recreated.list_reports(dossier)
        contents = [
            await recreated.read_report(dossier, item.relative_path) for item in artifacts.reports
        ]
        assert {c.content for c in contents} == {"# Intake\r\n", "# Updated 🏦"}


async def test_confluence_isolates_subjects_issuers_and_denies_missing_identity():
    reports, _ = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("private")).dossier_id
        await reports.write_report(dossier, "deliverables/a.md", "secret")
    for other in (identity("bob"), identity(issuer="https://another.test")):
        with execution_scope(other):
            assert (await reports.list_dossiers()).dossiers == ()
            with pytest.raises(DossierNotFoundError):
                await reports.read_report(dossier, "deliverables/a.md")
            with pytest.raises(DossierNotFoundError):
                await reports.write_report(dossier, "deliverables/a.md", "overwrite")
    with pytest.raises(MissingExecutionIdentityError):
        await reports.list_dossiers()


async def test_confluence_reconciles_lost_create_and_update_without_duplicates():
    reports, client = service()
    client.fail_after_write = True
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("timeout")).dossier_id
        await reports.write_report(dossier, "deliverables/a.md", "one")
        await reports.write_report(dossier, "deliverables/a.md", "two")
        assert (await reports.read_report(dossier, "deliverables/a.md")).content == "two"
    assert len(client.pages) == 3
    assert len([n for n, _ in client.calls if n == "confluence_create_page"]) == 2


async def test_confluence_does_not_report_an_unpersisted_write_as_success():
    reports, client = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier("failure")).dossier_id
        client.fail_before_write = True
        with pytest.raises(StorageUnavailableError):
            await reports.write_report(dossier, "deliverables/a.md", "one")
        assert (await reports.list_reports(dossier)).reports == ()


async def test_confluence_serializes_quota_checks_and_replacements():
    reports, _ = service(max_report_bytes=10, max_dossier_bytes=15)
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier()).dossier_id
        results = await asyncio.gather(
            reports.write_report(dossier, "deliverables/a.md", "a" * 10),
            reports.write_report(dossier, "deliverables/b.md", "b" * 10),
            return_exceptions=True,
        )
        assert sum(isinstance(r, ReportQuotaExceededError) for r in results) == 1
        path = (await reports.list_reports(dossier)).reports[0].relative_path
        await reports.write_report(dossier, path, "short")
        await reports.write_report(dossier, "deliverables/c.md", "c" * 10)
        with pytest.raises(ReportQuotaExceededError):
            await reports.write_report(dossier, "deliverables/too-big.md", "x" * 11)


async def test_confluence_lists_all_children_over_remote_pagination_boundary():
    reports, client = service()
    with execution_scope(identity()):
        ids = [(await reports.initialize_dossier(str(i))).dossier_id for i in range(51)]
        dossiers = []
        cursor = ""
        while True:
            page = await reports.list_dossiers(limit=20, cursor=cursor)
            dossiers.extend(page.dossiers)
            cursor = page.next_cursor
            if not cursor:
                break
        assert {d["dossier_id"] for d in dossiers} == set(ids)
        dossier = ids[0]
        for index in range(51):
            await reports.write_report(dossier, f"raw_findings/{index}.md", str(index))
        assert len((await reports.list_reports(dossier)).reports) == 51
        assert any(
            n == "confluence_get_page_children" and a["start"] == 50 for n, a in client.calls
        )


async def test_confluence_rejects_moved_pages_and_corrupted_source():
    reports, client = service()
    with execution_scope(identity()):
        dossier = (await reports.initialize_dossier()).dossier_id
        await reports.write_report(dossier, "deliverables/a.md", "source")
        report_page = client.pages["3"]
        report_page["content"]["value"] = report_page["content"]["value"].replace(
            '"byte_size": 6', '"byte_size": 7'
        )
        with pytest.raises(StorageIntegrityError):
            await reports.read_report(dossier, "deliverables/a.md")
        client.parents["2"] = "elsewhere"
        # A dossier page moved outside the managed hierarchy is no longer discoverable by
        # the owner-scoped scan, and is correctly treated as inaccessible rather than found.
        with pytest.raises(DossierNotFoundError):
            await reports.list_reports(dossier)


async def test_actual_mcp_http_transport_with_synthetic_atlassian_tools():
    import json
    import socket

    import uvicorn

    try:
        from mcp.server.mcpserver import MCPServer
    except ModuleNotFoundError:
        from mcp.server.fastmcp import FastMCP as MCPServer

    from maf_due_diligence_agent.infrastructure.storage.atlassian_mcp import AtlassianMCPClient

    fake = FakeAtlassian()
    server = MCPServer("Synthetic Atlassian")

    @server.tool()
    async def confluence_get_page(
        page_id: str | None = None,
        title: str | None = None,
        space_key: str | None = None,
        include_metadata: bool = True,
        convert_to_markdown: bool = False,
    ) -> str:
        arguments = {"page_id": page_id} if page_id is not None else {"title": title}
        page = await fake.call("confluence_get_page", **arguments)
        return json.dumps(
            page
            if page is not None
            else {
                "error": f"Page with title '{title}' not found in space '{space_key}'.",
            }
        )

    @server.tool()
    async def confluence_get_page_children(
        parent_id: str,
        start: int = 0,
        limit: int = 50,
        include_content: bool = False,
    ) -> str:
        return json.dumps(
            await fake.call(
                "confluence_get_page_children",
                parent_id=parent_id,
                start=start,
                limit=limit,
            )
        )

    @server.tool()
    async def confluence_create_page(
        space_key: str,
        title: str,
        content: str,
        parent_id: str,
        content_format: str = "storage",
    ) -> str:
        return json.dumps(
            await fake.call(
                "confluence_create_page",
                space_key=space_key,
                title=title,
                content=content,
                parent_id=parent_id,
                content_format=content_format,
            )
        )

    @server.tool()
    async def confluence_update_page(
        page_id: str,
        title: str,
        content: str,
        content_format: str = "storage",
    ) -> str:
        return json.dumps(
            await fake.call(
                "confluence_update_page",
                page_id=page_id,
                title=title,
                content=content,
                content_format=content_format,
            )
        )

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    host = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level="error"))
    serving = asyncio.create_task(host.serve(sockets=[listener]))
    connector = AtlassianMCPClient(f"http://127.0.0.1:{port}/mcp", timeout_seconds=5)
    store = ConfluenceReportStore(connector, "BANK", "1")
    try:
        for _ in range(500):
            if host.started:
                break
            if serving.done():
                await serving
            await asyncio.sleep(0.01)
        assert host.started
        await store.connect()
        reports = ReportService(store)
        with execution_scope(identity()):
            dossier = (await reports.initialize_dossier("HTTP simulation")).dossier_id
            await reports.write_report(dossier, "deliverables/http.md", "# Exact 🏦\r\n")
            await reports.write_report(dossier, "deliverables/http.md", "# Updated 🏦\r\n")
            assert (
                await reports.read_report(dossier, "deliverables/http.md")
            ).content == "# Updated 🏦\r\n"
            assert len((await reports.list_dossiers()).dossiers) == 1
        assert len(fake.pages) == 3
    finally:
        try:
            await store.close()
        finally:
            host.should_exit = True
            await asyncio.wait_for(serving, timeout=10)
            listener.close()
