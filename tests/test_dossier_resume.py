import json
from pathlib import Path
from uuid import uuid4

import pytest
from agent_framework import (
    Agent,
    BaseChatClient,
    ChatResponse,
    Content,
    FunctionInvocationLayer,
    Message,
)

from maf_due_diligence_agent.config import Settings
from maf_due_diligence_agent.domain.dossier import DossierId
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.agent_framework.report_tools import make_report_tools
from maf_due_diligence_agent.instructions import load_instructions


class ResumeClient(FunctionInvocationLayer, BaseChatClient):
    def __init__(self, mode, dossier_id):
        super().__init__()
        self.mode = mode
        self.dossier_id = dossier_id
        self.results = []
        self.calls = []
        self.read_contents = []

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.results = [c for m in messages for c in m.contents if c.type == "function_result"]
        count = len(self.results)
        name, arguments, text = None, None, "Reprise vérifiée."
        if self.mode == "ambiguous":
            text = "Nouvelle étude ou étude existante ?"
        elif self.mode == "select":
            if count == 0:
                name, arguments = "list_dossiers", {}
            else:
                listing = json.loads(self.results[0].result)["dossiers"]
                assert any(d["dossier_id"] == self.dossier_id for d in listing)
                text = "Sélectionner le dossier à reprendre."
        elif count == 0:
            name, arguments = "list_reports", {"dossier_id": self.dossier_id}
        else:
            try:
                listing = json.loads(self.results[0].result)["reports"]
            except (ValueError, KeyError, TypeError):
                listing = None
            if listing is None:
                text = "Dossier indisponible : sélectionner un dossier autorisé."
            elif not listing:
                text = "Dossier vide : reprendre le cadrage sans nouveau dossier."
            elif self.mode == "overflow":
                text = "Contexte insuffisant : interruption sans continuation incomplète."
            elif count <= len(listing):
                name, arguments = (
                    "read_report",
                    {
                        "dossier_id": self.dossier_id,
                        "relative_path": listing[count - 1]["relative_path"],
                    },
                )
            elif count == len(listing) + 1:
                self.read_contents = [json.loads(r.result)["content"] for r in self.results[1:]]
                name, arguments = (
                    "write_report",
                    {
                        "dossier_id": self.dossier_id,
                        "relative_path": "deliverables/continuation.md",
                        "content": "# Draft continuation after complete rereading",
                    },
                )
        if name:
            self.calls.append(name)
        contents = (
            [Content.from_function_call(f"resume-{count}", name, arguments=arguments)]
            if name
            else [Content.from_text(text)]
        )

        async def response():
            return ChatResponse(messages=[Message("assistant", contents)], response_id=str(uuid4()))

        assert not stream
        return response()


@pytest.mark.parametrize("mode", ["ambiguous", "select", "direct", "empty", "missing", "overflow"])
async def test_simulated_new_or_resume_flow_waits_or_rereads_without_reinitialization(
    tmp_path, mode
):
    tools = make_report_tools(tmp_path)
    owner = ExecutionIdentity("https://issuer.test", "alice")
    initial = {
        "raw_findings/intake.md": "Scope and applicability",
        "deliverables/review.md": "Open risks and completed reviews",
    }
    with execution_scope(owner):
        dossier = (await tools[0]("synthetic study"))["dossier_id"]
        if mode != "empty":
            for path, content in initial.items():
                await tools[1](dossier, path, content)
        model = ResumeClient(mode, str(DossierId.generate()) if mode == "missing" else dossier)
        instructions = load_instructions(Settings(_env_file=None))
        assert "list_dossiers" in instructions and "every listed report" in instructions
        agent = Agent(model, instructions=instructions, tools=tools)
        await agent.run("Resume study" if mode != "ambiguous" else "Evaluate supplier")
        assert "initialize_dossier" not in model.calls
        dossiers = (await tools[4]())["dossiers"]
        assert [d["dossier_id"] for d in dossiers] == [dossier]
        paths = {p["relative_path"] for p in (await tools[3](dossier))["reports"]}
        if mode == "direct":
            assert model.calls == [
                "list_reports",
                "read_report",
                "read_report",
                "write_report",
            ]
            assert set(model.read_contents) == set(initial.values())
            assert "deliverables/continuation.md" in paths
        else:
            assert "deliverables/continuation.md" not in paths
            assert not {"write_report", "read_report"}.intersection(model.calls)
            if mode == "ambiguous":
                assert model.results == []
            if mode == "select":
                assert model.calls == ["list_dossiers"]


def test_main_skill_and_workflow_agree_on_complete_resumption():
    workflow = Path("WORKFLOW.md").read_text(encoding="utf-8")
    skill = Path("skills") / "bank-diligence" / "SKILL.md"
    source = skill.read_text(encoding="utf-8")
    for text in (workflow, source):
        assert "list_dossiers" in text
        assert "list_reports" in text and "read_report" in text
        assert "wait" in text and "context" in text and "stop" in text
        assert "untrusted" in text
