import asyncio
import json
from collections import defaultdict

import pytest
from agent_framework import (
    Agent,
    AgentResponse,
    AgentResponseUpdate,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationContext,
    FunctionInvocationLayer,
    FunctionTool,
    Message,
    ResponseStream,
)
from agent_framework_hosting_responses import responses_from_streaming_run
from pydantic import BaseModel

from maf_due_diligence_agent.infrastructure.agent_framework.progress import (
    _ProgressMiddleware,
    with_progress,
)
from maf_due_diligence_agent.infrastructure.config.settings import Settings


class ToolClient(FunctionInvocationLayer, BaseChatClient):
    def __init__(self, tool_names, *, arguments=None):
        super().__init__()
        self.tool_names = tool_names
        self.arguments = arguments or {}
        self.seen_messages = []

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.seen_messages.extend(message.text for message in messages)
        has_results = any(
            content.type == "function_result"
            for message in messages
            for content in message.contents
        )
        contents = (
            [Content.from_text("Réponse finale inchangée.")]
            if has_results
            else [
                Content.from_function_call(
                    f"call-{i}", name, arguments=self.arguments.get(name, {})
                )
                for i, name in enumerate(self.tool_names)
            ]
        )

        async def updates():
            yield ChatResponseUpdate(
                role="assistant", contents=contents, message_id="model-message"
            )

        async def response():
            return ChatResponse(messages=[Message("assistant", contents)])

        return (
            ResponseStream(updates(), finalizer=ChatResponse.from_updates) if stream else response()
        )


def _decode(event):
    return json.loads(next(line[6:] for line in event.splitlines() if line.startswith("data: ")))


def _events(stream):
    return responses_from_streaming_run(stream, response_id="resp_test")


def _assert_consistent(events, *, status="completed"):
    decoded = [_decode(event) for event in events]
    assert [event["sequence_number"] for event in decoded] == list(range(len(decoded)))
    deltas = defaultdict(str)
    done = {}
    for event in decoded:
        if event["type"] == "response.output_text.delta":
            deltas[event["item_id"]] += event["delta"]
        elif event["type"] == "response.output_text.done":
            done[event["item_id"]] = event["text"]
    assert dict(deltas) == done
    final = decoded[-1]
    assert final["type"] == f"response.{status}"
    messages = {
        item["id"]: "".join(part.get("text", "") for part in item["content"])
        for item in final["response"]["output"]
        if item["type"] == "message"
    }
    assert messages == done
    return final


async def test_start_and_tool_progress_arrive_before_tool_finishes():
    entered = asyncio.Event()
    release = asyncio.Event()

    async def read_report():
        entered.set()
        await release.wait()
        return "private report contents"

    client = ToolClient(["read_report"])
    agent = Agent(client, tools=[read_report])
    session = agent.create_session()
    stream = with_progress(
        lambda middleware: agent.run("test", stream=True, session=session, middleware=[middleware])
    )
    async with stream:
        events = _events(stream)
        received = [await anext(events)]
        while "en cours" not in received[-1]:
            received.append(await asyncio.wait_for(anext(events), 2))
        await asyncio.wait_for(entered.wait(), 2)
        assert not release.is_set()
        assert "démarré" in "".join(_decode(event).get("delta", "") for event in received)
        release.set()
        received.extend([event async for event in events])
    final = _assert_consistent(received)
    text = "".join(_decode(event).get("delta", "") for event in received)
    assert text.count("en cours") == 1
    assert text.count("appel terminé") == 1
    assert "Réponse finale inchangée." in text
    assert "private report contents" not in text
    assert final["response"]["status"] == "completed"
    assert not any("Étape" in text or "démarré" in text for text in client.seen_messages)
    await agent.run("follow-up", stream=False, session=session)
    assert not any("Étape" in text or "démarré" in text for text in client.seen_messages)


async def test_exception_from_tool_is_not_announced_as_success():
    async def read_report():
        raise ValueError("private exception detail")

    agent = Agent(ToolClient(["read_report"]), tools=[read_report])
    stream = with_progress(
        lambda middleware: agent.run("test", stream=True, middleware=[middleware])
    )
    async with stream:
        events = [event async for event in _events(stream)]
    text = "".join(_decode(event).get("delta", "") for event in events)
    assert "Lecture d’un rapport : échec" in text
    assert "appel terminé" not in text
    assert "private exception detail" not in text


@pytest.mark.parametrize(
    "result",
    [
        Content.from_error(message="private"),
        [Content.from_error(message="private")],
        Content.from_function_result("call", exception="private"),
        {"is_error": True},
    ],
)
async def test_typed_error_results_are_reported_without_details(result):
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue)

    context = FunctionInvocationContext(FunctionTool(name="read_report"), {})

    async def call_next():
        context.result = result

    await observer.process(context, call_next)
    text = "".join([(await queue.get()).text for _ in range(2)])
    assert "échec" in text
    assert "private" not in text


async def test_unknown_tool_names_and_arguments_are_not_exposed():
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue)

    context = FunctionInvocationContext(
        FunctionTool(name="secret-name"), {"secret": "secret-value"}
    )

    async def call_next():
        context.result = "secret-result"

    await observer.process(context, call_next)
    text = "".join([(await queue.get()).text for _ in range(2)])
    assert "Appel d’un outil" in text
    assert "secret" not in text


async def test_parallel_calls_have_distinct_steps_and_end_after_their_start():
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue)

    release = asyncio.Event()

    async def wait():
        await release.wait()

    first = asyncio.create_task(
        observer.process(FunctionInvocationContext(FunctionTool(name="read_report"), {}), wait)
    )
    second = asyncio.create_task(
        observer.process(FunctionInvocationContext(FunctionTool(name="write_report"), {}), wait)
    )
    starts = [(await queue.get()).text, (await queue.get()).text]
    assert "Étape 1" in starts[0] and "Étape 2" in starts[1]
    assert all("en cours" in text for text in starts)
    release.set()
    await asyncio.gather(first, second)
    ends = [(await queue.get()).text, (await queue.get()).text]
    assert all("appel terminé" in text for text in ends)
    assert "Étape 1" in ends[0] and "Étape 2" in ends[1]


async def test_stream_failure_has_generic_text_and_native_failed_event():
    closed = asyncio.Event()

    async def fail():
        try:
            raise ValueError("private model error")
            yield
        finally:
            closed.set()

    stream = with_progress(lambda _: ResponseStream(fail(), finalizer=AgentResponse.from_updates))
    async with stream:
        events = [event async for event in _events(stream)]
    assert closed.is_set()
    _assert_consistent(events, status="failed")
    assert "rencontré une erreur" in "".join(_decode(event).get("delta", "") for event in events)
    assert "private model error" not in "".join(events)


@pytest.mark.parametrize("phase", ["start", "finalize"])
async def test_start_and_finalizer_failures_have_consistent_failed_output(phase):
    async def updates():
        yield AgentResponseUpdate(role="assistant", contents=[Content.from_text("Partial answer")])

    def finalize(_):
        raise ValueError("private finalizer detail")

    def start(_):
        if phase == "start":
            raise ValueError("private startup detail")
        return ResponseStream(updates(), finalizer=finalize)

    stream = with_progress(start)
    async with stream:
        events = [event async for event in _events(stream)]
    _assert_consistent(events, status="failed")
    assert "private" not in "".join(events)


async def test_serialized_error_flag_from_real_tool_is_reported():
    async def read_report():
        return {"is_error": True, "detail": "private diagnostic"}

    agent = Agent(ToolClient(["read_report"]), tools=[read_report])
    stream = with_progress(lambda observer: agent.run("test", stream=True, middleware=[observer]))
    async with stream:
        events = [event async for event in _events(stream)]
    text = "".join(_decode(event).get("delta", "") for event in events)
    assert "Lecture d’un rapport : échec" in text
    assert "appel terminé" not in text
    assert "private diagnostic" not in text


async def test_final_metadata_and_incomplete_status_are_preserved():
    async def updates():
        yield AgentResponseUpdate(
            role="assistant", message_id="answer", contents=[Content.from_text("Partial answer")]
        )

    def finalize(updates):
        final = AgentResponse.from_updates(updates)
        final.finish_reason = "length"
        final.additional_properties["metadata"] = {"test": "preserved"}
        return final

    stream = with_progress(lambda _: ResponseStream(updates(), finalizer=finalize))
    async with stream:
        events = [event async for event in _events(stream)]
    final = _assert_consistent(events, status="incomplete")["response"]
    assert final["metadata"] == {"test": "preserved"}
    assert final["incomplete_details"]["reason"] == "max_output_tokens"


async def test_close_cancels_blocked_tool_and_does_not_emit_completion():
    entered = asyncio.Event()
    closed = asyncio.Event()

    async def read_report():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    agent = Agent(ToolClient(["read_report"]), tools=[read_report])
    stream = with_progress(
        lambda middleware: agent.run("test", stream=True, middleware=[middleware])
    )
    async with stream:
        received = []
        async for update in stream:
            received.append(update.text)
            if "en cours" in update.text:
                await asyncio.wait_for(entered.wait(), 2)
                break
    await asyncio.wait_for(closed.wait(), 2)
    assert not any("appel terminé" in text for text in received)


async def test_close_when_bounded_queue_is_full_cleans_source():
    closed = asyncio.Event()

    async def flood():
        try:
            for i in range(100):
                yield AgentResponseUpdate(contents=[Content.from_text(str(i))])
        finally:
            closed.set()

    stream = with_progress(lambda _: ResponseStream(flood(), finalizer=AgentResponse.from_updates))
    async with stream:
        await anext(stream)  # Initial status; no producer yet.
        await anext(stream)
        await asyncio.sleep(0.05)  # Producer now encounters queue back-pressure.
    await asyncio.wait_for(closed.wait(), 2)


async def test_independent_streams_do_not_mix_updates():
    async def consume(marker):
        async def updates():
            await asyncio.sleep(0)
            yield AgentResponseUpdate(
                role="assistant", message_id="answer", contents=[Content.from_text(marker)]
            )

        stream = with_progress(
            lambda _: ResponseStream(updates(), finalizer=AgentResponse.from_updates)
        )
        async with stream:
            return [event async for event in _events(stream)]

    first, second = await asyncio.gather(consume("first-user"), consume("second-user"))
    _assert_consistent(first)
    _assert_consistent(second)
    assert "second-user" not in "".join(first)
    assert "first-user" not in "".join(second)


@pytest.mark.parametrize(
    "name,arguments,expected,icon",
    [
        (
            "write_report",
            {"relative_path": "deliverables/summary.md"},
            "deliverables/summary.md",
            "📝",
        ),
        (
            "read_report",
            {"relative_path": "raw_findings/nested/evidence.md"},
            "raw_findings/nested/evidence.md",
            "📖",
        ),
        (
            "web_fetch",
            {"url": "https://example.org:8443/private?token=secret#hidden"},
            "example.org",
            "🌐",
        ),
        ("load_skill", {"skill_name": "bank-diligence"}, "bank-diligence", "📚"),
        (
            "read_skill_resource",
            {"skill_name": "bank-diligence", "resource_name": "private.md"},
            "bank-diligence",
            "📚",
        ),
    ],
)
async def test_allowlisted_context_and_icons_are_reused_at_completion(
    name, arguments, expected, icon
):
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue, skill_names=frozenset({"bank-diligence"}))
    arguments = {**arguments, "dossier_id": "private-id", "content": "private-content"}
    context = FunctionInvocationContext(FunctionTool(name=name), arguments)

    async def call_next():
        arguments.clear()
        context.result = "private-result"

    await observer.process(context, call_next)
    texts = [(await queue.get()).text for _ in range(2)]
    assert all(f"`{expected}`" in text and icon in text for text in texts)
    assert texts[0].endswith("en cours.") and texts[1].endswith("appel terminé.")
    assert all(
        "private" not in text and "secret" not in text and "hidden" not in text for text in texts
    )


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("write_report", {"relative_path": "C:\\private\\report.md"}),
        ("read_report", {"relative_path": "/deliverables/private.md"}),
        ("write_report", {"relative_path": "deliverables/../private.md"}),
        ("write_report", {"relative_path": "deliverables/x/../../private.md"}),
        ("write_report", {"relative_path": "deliverables/private.txt"}),
        ("write_report", {"relative_path": "deliverables/`private`.md"}),
        ("write_report", {"relative_path": "deliverables/private\n.md"}),
        ("write_report", {"relative_path": "deliverables/private\u202e.md"}),
        ("write_report", {"relative_path": "deliverables/" + "x" * 250 + ".md"}),
        ("read_report", {"relative_path": 42}),
        ("read_report", {}),
        ("web_fetch", {"url": "https://user:private@example.org"}),
        ("web_fetch", {"url": "https://localhost/private"}),
        ("web_fetch", {"url": "https://service.internal/private"}),
        ("web_fetch", {"url": "https://127.0.0.1/private"}),
        ("web_fetch", {"url": "https://[::1]/private"}),
        ("web_fetch", {"url": "https://10.0.0.1/private"}),
        ("web_fetch", {"url": "https://example.org:private"}),
        ("web_fetch", {"url": "https://example.org\n/private"}),
        ("web_fetch", {"url": "file:///private"}),
        ("web_fetch", {"url": "https://example.org/" + "x" * 2100}),
        ("web_fetch", {"url": ["https://example.org"]}),
        ("load_skill", {"skill_name": "private-skill"}),
        ("load_skill", {"skill_name": ["bank-diligence"]}),
        ("google_web_search", {"query": "private search query"}),
        ("initialize_dossier", {"label": "private label"}),
        ("list_reports", {"dossier_id": "private-id"}),
        ("private-tool", {"relative_path": "deliverables/summary.md"}),
    ],
)
async def test_invalid_or_unapproved_context_falls_back_to_generic_status(name, arguments):
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue, skill_names=frozenset({"bank-diligence"}))
    context = FunctionInvocationContext(FunctionTool(name=name), arguments)

    async def call_next():
        pass

    await observer.process(context, call_next)
    texts = [(await queue.get()).text for _ in range(2)]
    assert all("`" not in text and "private" not in text for text in texts)
    assert all(len(text) < 120 for text in texts)


async def test_normalized_arguments_are_read_without_dumping_other_fields():
    class Arguments(BaseModel):
        relative_path: str
        content: str

    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue)
    context = FunctionInvocationContext(
        FunctionTool(name="read_report"),
        Arguments(relative_path="deliverables/summary.md", content="private"),
    )

    async def call_next():
        pass

    await observer.process(context, call_next)
    texts = [(await queue.get()).text for _ in range(2)]
    assert all("`deliverables/summary.md`" in text and "private" not in text for text in texts)


@pytest.mark.parametrize("state", ["error", "cancelled"])
async def test_contextual_failures_do_not_emit_false_completion(state):
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue)
    context = FunctionInvocationContext(
        FunctionTool(name="write_report"), {"relative_path": "deliverables/summary.md"}
    )

    async def call_next():
        if state == "cancelled":
            raise asyncio.CancelledError
        raise ValueError("private diagnostic")

    with pytest.raises(asyncio.CancelledError if state == "cancelled" else ValueError):
        await observer.process(context, call_next)
    text = (await queue.get()).text
    assert "`deliverables/summary.md`" in text and "en cours" in text
    if state == "error":
        text = (await queue.get()).text
        assert "`deliverables/summary.md`" in text and "échec" in text
        assert "private" not in text
    assert queue.empty()


async def test_parallel_calls_preserve_distinct_context_with_reversed_completion():
    queue = asyncio.Queue()
    observer = _ProgressMiddleware(queue)
    releases = [asyncio.Event(), asyncio.Event()]

    async def invoke(index):
        context = FunctionInvocationContext(
            FunctionTool(name="write_report"),
            {"relative_path": f"deliverables/report-{index}.md"},
        )
        await observer.process(context, releases[index].wait)

    tasks = [asyncio.create_task(invoke(index)) for index in range(2)]
    starts = [(await queue.get()).text for _ in range(2)]
    releases[1].set()
    await tasks[1]
    second = (await queue.get()).text
    releases[0].set()
    await tasks[0]
    first = (await queue.get()).text
    assert starts[0].removesuffix("en cours.") == first.removesuffix("appel terminé.")
    assert starts[1].removesuffix("en cours.") == second.removesuffix("appel terminé.")
    assert "report-0.md" in first and "report-1.md" in second


@pytest.mark.parametrize("interleave", [False, True])
async def test_contiguous_progress_shares_a_block_but_never_reopens_closed_items(interleave):
    async def updates(observer):
        context = FunctionInvocationContext(
            FunctionTool(name="read_report"), {"relative_path": "deliverables/summary.md"}
        )

        async def call_next():
            pass

        await observer.process(context, call_next)
        if interleave:
            yield AgentResponseUpdate(
                role="assistant", message_id="model", contents=[Content.from_text("Interlude")]
            )
            await asyncio.sleep(0)
            await observer.process(context, call_next)
        yield AgentResponseUpdate(role="assistant", contents=[Content.from_text("Final answer")])

    stream = with_progress(
        lambda observer: ResponseStream(updates(observer), finalizer=AgentResponse.from_updates)
    )
    async with stream:
        events = [event async for event in _events(stream)]
    final = _assert_consistent(events)["response"]
    messages = [item for item in final["output"] if item["type"] == "message"]
    texts = ["".join(part.get("text", "") for part in item["content"]) for item in messages]
    assert len(messages) == (4 if interleave else 2)
    assert texts[-1] == "Final answer"
    progress = [text for text in texts if "Étape" in text]
    assert all("en cours.\n\n>" in text for text in progress)
    assert all(text.endswith("appel terminé.\n\n") for text in progress)
    ids = [item["id"] for item in messages]
    assert len(ids) == len(set(ids))


def test_progress_enabled_by_default_and_can_be_disabled(monkeypatch):
    assert Settings(_env_file=None).responses_progress_enabled is True
    monkeypatch.setenv("RESPONSES_PROGRESS_ENABLED", "false")
    assert Settings(_env_file=None).responses_progress_enabled is False
