"""Live checks of tracing: the real models and the real LangFuse service (add-tracing tasks 10.x).

These spend credit and send traces. They run only with `pytest --live -m live`, the
OpenRouter key, and both LangFuse keys in the environment or in `.env`; otherwise
every test here is skipped. No key is ever printed.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import pytest

from tastyai.agents import tracing
from tastyai.agents.llm import make_models
from tastyai.agents.orchestrator import Conversation
from tastyai.agents.tracing import LangfuseSink, Tracer
from tastyai.data import settings as S
from tests.scripted import run, scripted, understand

pytestmark = pytest.mark.live

READ_BACK_WAIT_S = 60  # spans reach the read API within seconds; this is the most a test waits


@pytest.fixture
def langfuse_keys():
    if not (os.environ.get(S.TRACE_PUBLIC_KEY_VAR, "").strip() and os.environ.get(S.TRACE_SECRET_KEY_VAR, "").strip()):
        pytest.skip(f"live tracing test: {S.TRACE_PUBLIC_KEY_VAR} and {S.TRACE_SECRET_KEY_VAR} are not both set")


@pytest.fixture
def traced(langfuse_keys):
    """A tracer on the real service, whose keys were checked."""
    tracer = tracing.from_environment()
    assert tracer.on, tracing.describe_reason(tracer.reason)
    assert tracer.check() == "", f"the keys were not accepted: {tracing.describe_reason(tracer.reason)}"
    yield tracer
    tracer.send()


def field(item: Any, name: str) -> Any:
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def observations(tracer: Tracer, trace_id: str, *, wanted: set[str], fields: str) -> list[Any]:
    """The observations of a trace, read back from the service, once those named in `wanted` are there."""
    assert isinstance(tracer.sink, LangfuseSink)
    client = tracer.sink.client
    deadline = time.monotonic() + READ_BACK_WAIT_S
    found: list[Any] = []
    while time.monotonic() < deadline:
        found = list(client.api.observations.get_many(trace_id=trace_id, fields=fields, limit=200).data)
        if wanted <= {field(o, "name") for o in found}:
            return found
        time.sleep(2)
    pytest.fail(f"trace {trace_id} not read back in {READ_BACK_WAIT_S} s: found {sorted({field(o, 'name') for o in found})}")


def test_one_turn_read_back(traced):
    """Scenario "One turn read back": the session, the step understand and a model call with tokens and cost."""
    models = make_models()

    async def go():
        conversation = Conversation(models.orchestrator, lambda brief: None, None, translator=models.translator, tracer=traced)
        return conversation, await conversation.send("hello, what can you do?")

    conversation, turn = run(go())
    assert turn.trace.status == "on" and turn.trace.trace_id
    assert traced.send()
    found = observations(
        traced, turn.trace.trace_id, wanted={"turn", "understand", "orchestrator-understand"}, fields="basic,usage,model"
    )
    root = next(o for o in found if field(o, "name") == "turn")
    assert field(root, "session_id") == conversation.session_id
    call = next(o for o in found if field(o, "name") == "orchestrator-understand")
    usage = field(call, "usage_details") or {}
    assert usage.get("input", 0) > 0 and usage.get("output", 0) > 0
    assert (field(call, "total_cost") or 0) > 0
    print(f"\n[tracing] trace {turn.trace.trace_id}: {len(found)} observations, model {field(call, 'model')}, "
          f"usage {usage}, cost {field(call, 'total_cost')}, our cost {turn.usage.cost_usd}")  # fmt: skip


def test_a_turn_without_its_content(langfuse_keys, monkeypatch):
    """Task 10.7: with the content off, the trace read back holds no message and no reply."""
    monkeypatch.setenv(S.TRACE_CONTENT_VAR, "off")
    tracer = tracing.from_environment()
    assert tracer.check() == "" and not tracer.content
    message, reply = "a secret dinner for Ana", "A reply that must not be recorded."

    async def go():
        conversation = Conversation(scripted(understand("answer", reply=reply)), lambda brief: None, None, tracer=tracer)
        return await conversation.send(message)

    turn = run(go())
    assert tracer.send()
    found = observations(tracer, turn.trace.trace_id, wanted={"turn", "understand"}, fields="basic,io,metadata")
    everything = json.dumps([o if isinstance(o, dict) else o.model_dump() for o in found], default=str)
    assert message not in everything and reply not in everything and "Ana" not in everything
    assert all(field(o, "input") in (None, "", "null") and field(o, "output") in (None, "", "null") for o in found)


def test_the_time_tracing_adds(traced):
    """Task 10.6: one turn with the scripted model, traced on the real service and not traced."""

    def timed(tracer: Tracer) -> float:
        async def go():
            conversation = Conversation(
                scripted(*[understand("answer", reply="ok") for _ in range(5)]), lambda brief: None, None, tracer=tracer
            )
            seconds = []
            for _ in range(5):
                started = time.perf_counter()
                await conversation.send("hello")
                seconds.append(time.perf_counter() - started)
            return sorted(seconds)[2]  # the median of five turns

        return run(go())

    plain, with_tracing = timed(Tracer()), timed(traced)
    started = time.perf_counter()
    assert traced.send()
    sending = time.perf_counter() - started
    print(f"\n[tracing] median turn: {plain * 1000:.1f} ms untraced, {with_tracing * 1000:.1f} ms traced; "
          f"sending at the end: {sending:.2f} s")  # fmt: skip
    assert with_tracing - plain < 0.05  # sending happens in the background, not in the turn
