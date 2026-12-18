"""Scores on traces and sessions, and the traces of an evaluation kept apart (add-evaluation-suite, tasks 6.x).

Spec: conversation-tracing, "Records scores on a trace and on a session" and
"Keeps the traces of an evaluation apart".
"""

from __future__ import annotations

import logging

import pytest

from tastyai.agents.tracing import LangfuseSink, TraceLabels, Tracer, from_environment
from tastyai.data import settings as S
from tests.scripted import scripted, understand
from tests.test_orchestrator_tracing import converse
from tests.traced import KeepingSink
from tests.tracing_service import TracingService


def one_turn(tracer):
    with tracer.turn("turn", TraceLabels(session_id="s-1")) as root:
        pass
    return root


# ---------------------------------------------------------------- kept, and sent through a sink (6.1)


def test_tracing_is_off():
    """Scenario: Tracing is off - the score is kept with the record of the turn, and nothing is sent."""
    tracer = Tracer()
    root = one_turn(tracer)
    score = tracer.score("check.rule.diet", False, record=root, comment="not vegetarian")
    assert root.scores == [score] and score.kind == "BOOLEAN"
    assert score.as_dict() == {"name": "check.rule.diet", "value": False, "comment": "not vegetarian"}
    session = tracer.score("case.passed", True, session_id="s-1")
    assert tracer.scores == [session] and session.trace_id == ""


def test_a_sink_gets_scores_with_their_target():
    sink = KeepingSink()
    tracer = Tracer(sink)
    root = one_turn(tracer)
    tracer.score("judge.relevance", 4, record=root, comment="fits")
    tracer.score("case.cost_usd", 0.011, session_id="s-1")
    assert [(s.name, s.value, s.trace_id, s.session_id, s.kind) for s in sink.scores] == [
        ("judge.relevance", 4, "trace-1", "", "NUMERIC"),
        ("case.cost_usd", 0.011, "", "s-1", "NUMERIC"),
    ]


def test_a_turn_whose_sink_failed_sends_no_score():
    sink = KeepingSink()
    tracer = Tracer(sink)
    root = one_turn(tracer)
    root.sink_failed = True
    tracer.score("judge.language", 5, record=root)
    assert sink.scores == [] and len(root.scores) == 1


# ---------------------------------------------------------------- a failure (6.3)


def test_the_service_fails(caplog):
    """Scenario: The service fails - one line is logged, and nothing raises."""
    tracer = Tracer(KeepingSink(fail_on="score"))
    root = one_turn(tracer)
    with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
        for n in range(3):
            tracer.score(f"check.{n}", True, record=root)
    assert [r.message for r in caplog.records if "scores not sent" in r.message] == [
        "scores not sent: RuntimeError: the sink broke"
    ]
    assert len(root.scores) == 3


# ---------------------------------------------------------------- tags (6.4, without the service)


def test_tags_are_added_to_every_trace():
    sink = KeepingSink()
    base = Tracer(sink)
    base.checked = True
    tagged = base.with_tags(S.EVAL_TRACE_TAG, "run:r1", "case:demo-es")
    assert tagged.sink is sink and tagged.checked and tagged.content == base.content
    converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tagged)
    assert sink.labels[-1].tags == (S.TRACE_TAG, "eval", "run:r1", "case:demo-es")


# ---------------------------------------------------------------- against the stand-in service (6.2, 6.4)


@pytest.fixture
def service():
    service = TracingService()
    yield service
    service.close()


def sink_for(service, **options):
    return LangfuseSink(service.public_key, service.secret_key, service.base_url, **options)


def test_a_score_on_a_turn_and_a_score_on_a_session(service):
    """Scenarios: A score on a turn; A score on a session."""
    sink = sink_for(service)
    try:
        tracer = Tracer(sink)
        turn = converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tracer).turns[0]
        tracer.score("judge.relevance", 4, record=turn.record, comment="the recipes fit")
        tracer.score("case.passed", True, session_id="eval-r1-demo-es-1")
        assert tracer.send()
    finally:
        sink.client.shutdown()
    by_name = {s["name"]: s for s in service.scores}
    judged = by_name["judge.relevance"]
    assert judged["traceId"] == turn.trace.trace_id and judged["value"] == 4.0
    assert judged["dataType"] == "NUMERIC" and judged["comment"] == "the recipes fit"
    passed = by_name["case.passed"]
    assert passed["sessionId"] == "eval-r1-demo-es-1" and passed["dataType"] == "BOOLEAN" and passed["value"] == 1.0
    assert "traceId" not in passed


def test_a_trace_of_an_evaluation(service, monkeypatch):
    """Scenario: A trace of an evaluation - its environment and its tags mark it."""
    monkeypatch.setenv(S.TRACE_PUBLIC_KEY_VAR, service.public_key)
    monkeypatch.setenv(S.TRACE_SECRET_KEY_VAR, service.secret_key)
    monkeypatch.setenv(S.TRACE_BASE_URL_VAR, service.base_url)
    tracer = from_environment(environment=S.EVAL_ENVIRONMENT)
    try:
        tagged = tracer.with_tags(S.EVAL_TRACE_TAG, "run:r1", "case:demo-es")
        turn = converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tagged).turns[0]
        tagged.score("check.rule.limits", True, record=turn.record)
        assert tracer.send()
    finally:
        tracer.sink.client.shutdown()
    assert service.attribute("langfuse.environment") == {"evaluation"}
    assert ("tastyai", "eval", "run:r1", "case:demo-es") in service.attribute("langfuse.trace.tags")
    assert service.scores[0]["environment"] == "evaluation"


def test_a_trace_of_a_person(service):
    """Scenario: A trace of a person - no mark of an evaluation."""
    sink = sink_for(service)
    try:
        tracer = Tracer(sink)
        converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tracer)
        assert tracer.send()
    finally:
        sink.client.shutdown()
    assert "evaluation" not in service.attribute("langfuse.environment")
    tags = {t for value in service.attribute("langfuse.trace.tags") if value for t in value}
    assert tags == {"tastyai"}


def test_a_refused_score_does_not_stop_anything(service):
    service.refuse_scores = True
    sink = sink_for(service)
    try:
        tracer = Tracer(sink)
        turn = converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tracer).turns[0]
        tracer.score("judge.language", 5, record=turn.record)
        tracer.send()
    finally:
        sink.client.shutdown()
    assert service.scores == [] and turn.record.scores[0].value == 5
