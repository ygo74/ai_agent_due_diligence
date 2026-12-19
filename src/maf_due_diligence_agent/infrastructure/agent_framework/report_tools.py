"""MAF-facing Markdown report tools.

This module is the only place allowed to know about the Microsoft Agent
Framework's tool conventions for this bounded context. It exposes plain,
type-hinted, docstring-documented callables; `agent_framework.normalize_tools`
(used internally whenever an `Agent` is given a `tools=[...]` list) converts
plain callables into `FunctionTool` instances automatically, so these
functions can be passed to an `Agent` (or any other MAF tool consumer)
exactly as returned, with no extra wrapping required.

Public interface
-----------------
``make_report_tools(root, max_report_bytes, max_dossier_bytes) -> list[callable]``
    The primary factory. Builds the default local-filesystem-backed toolset.

``report_tools_for_service(service) -> list[callable]``
    Builds the toolset from an already-constructed
    :class:`~maf_due_diligence_agent.application.service.ReportService`, for
    callers that want a different storage backend or a shared service
    instance (e.g. tests).

Every tool reads the caller's execution identity from
``domain.execution.current_execution_identity()``; it is never accepted as a
tool argument, and no caller-supplied identity field is ever threaded through
tool arguments or stored as shared mutable state. The dossier id is the only
piece of metadata carried through tool arguments, and it is opaque and
validated. Parent middleware is expected to authenticate the caller and wrap
the invocation (including streaming responses) with
``domain.execution.execution_scope(identity)`` before these tools run.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from ...application.service import ReportService
from ...application.study_workflow import StudyWorkflowError
from ..storage.local_store import LocalReportStore
from .report_manifest import record_reports
from .study_workflow import require_workflow


def report_tools_for_service(
    service: ReportService, *, require_study_choice: bool = False
) -> list[Any]:
    """Build five async report tool callables bound to ``service``.

    Returns a list of plain functions suitable for an Agent Framework
    ``tools=[...]`` argument (or any other MAF entry point that accepts
    callables / ``FunctionTool`` instances):

    * ``initialize_dossier(label: str = "") -> dict[str, str]``
    * ``write_report(dossier_id: str, relative_path: str, content: str) -> dict``
    * ``read_report(dossier_id: str, relative_path: str) -> dict[str, str]``
    * ``list_reports(dossier_id: str) -> dict[str, object]``
    * ``list_dossiers(limit: int = 20, cursor: str = "") -> dict[str, object]``

    Direct callers must await these functions.
    """

    async def initialize_dossier(
        label: Annotated[str, "Optional human-readable label for the new dossier."] = "",
    ) -> dict[str, str]:
        """Create a new, isolated dossier for the current caller and return its opaque id."""
        workflow = require_workflow(require_study_choice=require_study_choice)
        if workflow is None:
            return (await service.initialize_dossier(label)).as_dict()
        workflow.guard.authorize_initialize(workflow.session_key)
        try:
            result = (await service.initialize_dossier(label)).as_dict()
        except BaseException:
            workflow.guard.release_initialize(workflow.session_key)
            raise
        dossier_id = result.get("dossier_id")
        if not isinstance(dossier_id, str) or not dossier_id:
            workflow.guard.release_initialize(workflow.session_key)
            raise StudyWorkflowError("initialize_dossier succeeded but no dossier id was returned.")
        workflow.guard.record_initialize(workflow.session_key, dossier_id)
        return result

    async def write_report(
        dossier_id: Annotated[str, "Opaque dossier id returned by initialize_dossier."],
        relative_path: Annotated[
            str,
            "Markdown file path inside the dossier, starting with 'raw_findings/' or "
            "'deliverables/' and ending in '.md', e.g. 'deliverables/summary.md'.",
        ],
        content: Annotated[str, "Markdown content to persist."],
    ) -> dict[str, str | int]:
        """Write (or overwrite) a Markdown report inside an existing dossier."""
        workflow = require_workflow(require_study_choice=require_study_choice)
        if workflow is not None:
            workflow.guard.authorize_write(workflow.session_key, dossier_id)
        result = (await service.write_report(dossier_id, relative_path, content)).as_dict()
        record_reports(dossier_id, [result])
        return result

    async def read_report(
        dossier_id: Annotated[str, "Opaque dossier id."],
        relative_path: Annotated[str, "Markdown file path to read, e.g. 'raw_findings/notes.md'."],
    ) -> dict[str, str]:
        """Read a Markdown report's content from an existing dossier."""
        workflow = require_workflow(require_study_choice=require_study_choice)
        if workflow is not None:
            workflow.guard.authorize_read(workflow.session_key, dossier_id)
        result = (await service.read_report(dossier_id, relative_path)).as_dict()
        if workflow is not None:
            workflow.guard.record_read_report(workflow.session_key, dossier_id, relative_path)
        return result

    async def list_reports(
        dossier_id: Annotated[str, "Opaque dossier id."],
    ) -> dict[str, object]:
        """List every Markdown report currently stored inside an existing dossier."""
        workflow = require_workflow(require_study_choice=require_study_choice)
        if workflow is not None:
            workflow.guard.authorize_read(workflow.session_key, dossier_id)
        result = (await service.list_reports(dossier_id)).as_dict()
        record_reports(dossier_id, result["reports"])
        if workflow is not None:
            workflow.guard.record_list_reports(
                workflow.session_key,
                dossier_id,
                [entry.get("relative_path", "") for entry in result["reports"]],
            )
        return result

    async def list_dossiers(
        limit: Annotated[int, "Number of authorized dossiers to return, from 1 to 50."] = 20,
        cursor: Annotated[str, "Opaque next_cursor returned by a previous listing."] = "",
    ) -> dict[str, object]:
        """List the current caller's dossiers for selecting an existing study to resume."""
        require_workflow(require_study_choice=require_study_choice)
        return (await service.list_dossiers(limit, cursor)).as_dict()

    return [initialize_dossier, write_report, read_report, list_reports, list_dossiers]


def make_report_tools(
    root: Path,
    max_report_bytes: int = 2_000_000,
    max_dossier_bytes: int = 50_000_000,
) -> list[Any]:
    """Build the default report toolset backed by a local filesystem store.

    Args:
        root: Directory under which all dossiers are persisted. Created if missing.
        max_report_bytes: Maximum size, in bytes, of a single Markdown report.
        max_dossier_bytes: Maximum aggregate size, in bytes, of all reports in one dossier.

    Returns:
        The five async callables documented in :func:`report_tools_for_service`.
    """
    store = LocalReportStore(
        Path(root),
        max_report_bytes=max_report_bytes,
        max_dossier_bytes=max_dossier_bytes,
    )
    service = ReportService(store)
    return report_tools_for_service(service)
