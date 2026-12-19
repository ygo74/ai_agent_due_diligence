"""Factory and lifecycle helpers for the configured report store backend.

``create_app`` must stay free of backend branching or ``isinstance`` checks:
all backend selection happens here, and the async lifecycle (connecting and
closing a remote session, when the backend has one) is handled generically
through duck typing so new backends do not require bootstrap changes.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ..infrastructure.config.settings import Settings
from ..infrastructure.storage.atlassian_mcp import AtlassianMCPClient
from ..infrastructure.storage.confluence_store import ConfluenceReportStore
from ..infrastructure.storage.local_store import LocalReportStore

ReportStore = ConfluenceReportStore | LocalReportStore


def create_report_store(settings: Settings) -> ReportStore:
    """Build the report store backend selected by ``settings``."""
    quotas = {
        "max_report_bytes": settings.max_report_bytes,
        "max_dossier_bytes": settings.max_dossier_bytes,
    }
    if settings.report_store == "confluence":
        return ConfluenceReportStore(
            AtlassianMCPClient(
                settings.confluence_mcp_url,
                token=settings.confluence_mcp_token,
                timeout_seconds=settings.confluence_mcp_timeout_seconds,
                max_result_bytes=settings.confluence_mcp_max_result_bytes,
            ),
            settings.confluence_space_key,
            settings.confluence_parent_page_id,
            base_url=settings.confluence_base_url,
            **quotas,
        )
    return LocalReportStore(
        settings.reports_root, public_base_url=settings.public_base_url, **quotas
    )


@asynccontextmanager
async def report_store_lifespan(report_store: ReportStore) -> AsyncIterator[None]:
    """Connect and close ``report_store`` for one application lifespan cycle.

    Backends without a remote session (e.g. the local filesystem store) are
    skipped entirely: the distinction is made by duck typing on ``connect``/
    ``close`` rather than by checking the backend's concrete type. Cleanup is
    always attempted, even if ``connect`` itself failed, matching the
    previous explicit bootstrap behaviour.
    """
    connect = getattr(report_store, "connect", None)
    close = getattr(report_store, "close", None)
    if connect is None:
        yield
        return
    try:
        await connect()
        yield
    finally:
        if close is not None:
            await close()
