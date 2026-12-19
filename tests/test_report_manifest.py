import asyncio
import json
from collections import defaultdict

import pytest
from agent_framework import (
    Agent,
    AgentResponse,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
)
from agent_framework_hosting_responses import responses_from_streaming_run

from maf_due_diligence_agent.infrastructure.agent_framework.report_manifest import (
    ReportManifestMiddleware,
    _final,
    manifest_section,
    record_reports,
)


@pytest.mark.parametrize(
    "heading",
    ["### Rapports enregistrés :", "### **Rapports enregistrés**", "## RAPPORTS ENREGISTRÉS"],
)
@pytest.mark.parametrize("has_manifest", [False, True])
def test_saved_report_heading_variants_never_preserve_generated_links(heading, has_manifest):
    response = AgentResponse(
        messages=[
            Message(
                "assistant",
                [
                    Content.from_text(
                        f"Conclusion.\n\n{heading}\n- [Inventé](https://localhost/fake.md)\n\n"
                        "### Revue humaine\nÀ valider."
                    )
                ],
            )
        ]
    )
    result = _final(
        response, "### Rapports enregistrés\n- Réel — lien indisponible." if has_manifest else ""
    )
    assert "localhost" not in result.text
    assert "### Revue humaine" in result.text
    assert result.text.count("### Rapports enregistrés") == int(has_manifest)


class ManifestClient(FunctionInvocationLayer, BaseChatClient):
    def __init__(self):
        super().__init__()

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        has_results = any(c.type == "function_result" for m in messages for c in m.contents)
        contents = (
            [
                Content.from_text(
                    "Conclusion.\n\n### Sources publiques citées\n- Source A\n\n"
                    "### Rapports enregistrés\n\n"
                    "- [Inventé](https://localhost/deliverables/fake.md)\n\n"
                    "### Revue humaine\nValidation requise."
                )
            ]
            if has_results
            else [
                Content.from_text("Brouillon.\n\n### Sources publiques citées\n- Source A\n\n"),
                Content.from_function_call("save", "save_report", arguments={}),
            ]
        )

        async def updates():
            if has_results:
                for fragment in [
                    "Conclusion.\n\n### Sources publiques ",
                    "citées\n- Source A\n\n### Rapports ",
                    "enregistrés\n\n- [Inventé](https://localhost/fake.md)\n",
                    "\n### Revue humaine\nValidation requise.",
                ]:
                    yield ChatResponseUpdate(
                        role="assistant", message_id="final", contents=[Content.from_text(fragment)]
                    )
            else:
                yield ChatResponseUpdate(role="assistant", message_id="tool", contents=contents)

        async def response():
            return ChatResponse(messages=[Message("assistant", contents)])

        return (
            ResponseStream(updates(), finalizer=ChatResponse.from_updates) if stream else response()
        )


@pytest.mark.parametrize("streaming", [False, True])
async def test_verified_manifest_replaces_generated_links_in_response_and_stream(streaming):
    async def save_report():
        record_reports(
            "dossier",
            [
                {
                    "relative_path": "deliverables/risk-register.md",
                    "url": "https://company.atlassian.net/wiki/spaces/BANK/pages/42",
                    "byte_size": 1,
                }
            ],
        )
        return "saved"

    agent = Agent(ManifestClient(), tools=[save_report], middleware=[ReportManifestMiddleware()])
    if streaming:
        stream = agent.run("test", stream=True)
        async with stream:
            text = "".join([update.text async for update in stream])
            response = await stream.get_final_response()
        assert "localhost" not in text
        assert text.count("### Rapports enregistrés") == 1
        assert "pages/42" in text
        assert response.text == text
    else:
        response = await agent.run("test")
    assert "Brouillon" not in response.text
    assert response.text.count("### Sources publiques citées") == 1
    assert "localhost" not in response.text
    assert response.text.count("### Rapports enregistrés") == 1
    assert "[Registre des risques]" in response.text
    assert "### Revue humaine" in response.text
    assert "Validation requise." in response.text


async def test_manifest_does_not_leak_between_concurrent_runs():
    async def run(identifier):
        async def save_report():
            await asyncio.sleep(0)
            record_reports(
                identifier,
                [
                    {
                        "relative_path": f"deliverables/{identifier}.md",
                        "url": f"https://agent.test/{identifier}",
                    }
                ],
            )
            return "saved"

        agent = Agent(
            ManifestClient(), tools=[save_report], middleware=[ReportManifestMiddleware()]
        )
        return (await agent.run("test")).text

    alice, bob = await asyncio.gather(run("alice"), run("bob"))
    assert "agent.test/alice" in alice and "agent.test/bob" not in alice
    assert "agent.test/bob" in bob and "agent.test/alice" not in bob


async def test_manifest_responses_stream_deltas_match_completed_message():
    async def save_report():
        record_reports(
            "dossier",
            [{"relative_path": "deliverables/summary.md", "url": "https://agent.test/report"}],
        )
        return "saved"

    agent = Agent(ManifestClient(), tools=[save_report], middleware=[ReportManifestMiddleware()])
    stream = agent.run("test", stream=True)
    async with stream:
        events = [
            event
            async for event in responses_from_streaming_run(stream, response_id="resp_manifest")
        ]
    decoded = [
        json.loads(next(line[6:] for line in event.splitlines() if line.startswith("data: ")))
        for event in events
    ]
    deltas = defaultdict(str)
    for event in decoded:
        if event["type"] == "response.output_text.delta":
            deltas[event["item_id"]] += event["delta"]
    final = decoded[-1]
    assert final["type"] == "response.completed"
    messages = {
        item["id"]: "".join(part.get("text", "") for part in item["content"])
        for item in final["response"]["output"]
        if item["type"] == "message"
    }
    assert dict(deltas) == messages
    text = "".join(deltas.values())
    assert "Brouillon" not in text
    assert text.count("### Sources publiques citées") == 1


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://user:secret@example.test",
        "javascript:alert(1)",
        "https://example.test/>injection",
        "https://example.test/?token=secret",
    ],
)
def test_manifest_never_renders_missing_or_unsafe_links(url):
    section = manifest_section({("dossier", "deliverables/summary.md"): {"url": url}})
    assert "### Rapports enregistrés" in section
    assert "lien indisponible" in section
    assert "secret" not in section and "injection" not in section


def test_no_successful_reports_removes_invented_saved_section():
    response = AgentResponse(
        messages=[
            Message(
                "assistant",
                [
                    Content.from_text(
                        "Draft\n\n### Rapports enregistrés\n\n[Invented](https://localhost/a.md)\n\n"
                        "### Revue humaine\n\nRequired"
                    )
                ],
            )
        ]
    )
    cleaned = _final(response, "")
    assert "localhost" not in cleaned.text
    assert "Rapports enregistrés" not in cleaned.text
    assert "Draft" in cleaned.text and "Revue humaine" in cleaned.text
