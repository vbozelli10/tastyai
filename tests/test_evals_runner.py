"""The runner (add-evaluation-suite, tasks 7.x; design D4, D11, D14)."""

from __future__ import annotations

import pytest

from tastyai.agents.tracing import Tracer
from tastyai.evals.cases import CasesError, select
from tastyai.evals.runner import run_cases
from tests.conftest import QUICK_ID
from tests.evals_stand_ins import (
    ITALIAN,
    Opener,
    cases,
    hello_case,
    hello_reply,
    illustrator_factory,
    judge_model,
    search_case,
    search_replies,
    setup,
)
from tests.scripted import reply_text, run, scripted, understand
from tests.traced import KeepingSink


def go(case_list, s, tmp_path, **options):
    return run(run_cases(case_list, s, run_id="r1", run_dir=tmp_path, **options))


# ---------------------------------------------------------------- holding a case (7.1)


def test_a_case_is_held_turn_by_turn(tmp_path):
    result = go(cases(search_case()), setup(scripted(*search_replies())), tmp_path)
    [case] = result.cases
    assert case.error == "" and [t.turn.action for t in case.turns] == ["search", "present"]
    assert case.sessions == ["eval-r1-italian-1"]
    first, second = case.turns
    assert first.context.shown_ids[0] == QUICK_ID and first.context.latest == []
    assert second.context.latest[0] == QUICK_ID and second.context.presented_id == QUICK_ID
    assert second.context.said == ["a low-carb Italian dinner", "the first one"]
    assert (tmp_path / "memory" / "italian.sqlite3").exists()


def remembering_cases():
    returning = {
        "id": "returning", "language": "en", "about": "two sessions",
        "sessions": [
            {"messages": [{"say": "I'm vegetarian, a dinner please", "states": {"diet": ["vegetarian"]}}]},
            {"messages": [{"say": "hello again"}]},
        ],
    }  # fmt: skip
    return cases(returning, hello_case("next"))


def remembering_replies():
    return [
        understand("search", description="dinner", vegetarian=True),
        reply_text(),
        hello_reply(),  # the second session of "returning"
        hello_reply(),  # the case "next"
    ]


def test_a_case_of_two_sessions_and_cases_that_do_not_share_a_memory(tmp_path):
    """Scenarios: A case of two sessions; Cases do not share a memory."""
    s = setup(scripted(*remembering_replies()))
    result = go(remembering_cases(), s, tmp_path)
    returning, following = result.cases
    assert returning.sessions == ["eval-r1-returning-1", "eval-r1-returning-2"]
    second_session_turn = returning.turns[1].turn
    # The second session starts with what the first left: the vegetarian restriction is in its welcome
    state_messages = s.orchestrator.calls[2][0].content
    assert "vegetarian" in state_messages.lower()
    # The next case starts from nothing: its orchestrator call sees no remembered restriction
    assert "vegetarian: yes" not in s.orchestrator.calls[3][0].content.lower()
    assert following.turns[0].turn.reply.startswith("Hello!")
    assert second_session_turn.memory.status in ("saved", "unchanged")


def test_no_image_unless_asked(tmp_path):
    """Scenario: No image unless asked."""
    plain = go(cases(search_case()), setup(scripted(*search_replies()), illustrator=illustrator_factory()), tmp_path)
    assert plain.cases[0].turns[1].turn.image is None
    asked = go(
        cases(search_case("pictured", image=True)),
        setup(scripted(*search_replies()), illustrator=illustrator_factory()),
        tmp_path,
    )
    image = asked.cases[0].turns[1].turn.image
    assert image is not None and image.status == "generated"
    assert asked.cases[0].image_cost == pytest.approx(0.008)


# ---------------------------------------------------------------- a case that breaks (7.2)


def test_a_case_that_breaks(tmp_path):
    """Scenario: A case that breaks - recorded as failed with the reason, and the next case runs."""
    opener = Opener(broken=1)
    s = setup(scripted(understand("search", **ITALIAN), hello_reply()), opener=opener)
    result = go(cases(search_case("broken"), hello_case("after")), s, tmp_path)
    broken, after = result.cases
    assert "stopped answering" in broken.error and not broken.passed
    assert len(broken.turns) == 1  # the turns so far are kept
    assert after.error == "" and after.turns[0].turn.action == "answer"
    assert opener.starts == 2  # started again after the case that broke


def test_a_case_that_raises_is_recorded(tmp_path):
    s = setup(scripted(RuntimeError("the model broke"), RuntimeError("again"), hello_reply()))
    s.orchestrator = None  # the conversation cannot be built: the case raises
    result = go(cases(hello_case("first")), s, tmp_path)
    assert result.cases[0].error and not result.cases[0].passed


# ---------------------------------------------------------------- checks, judgements and scores (7.3)


def test_scores_on_the_traces(tmp_path):
    """Scenarios: A failed check in the tracing service; A judgement in the tracing service."""
    sink = KeepingSink()
    s = setup(scripted(*search_replies()), judge=judge_model(), tracer=Tracer(sink))
    result = go(cases(search_case()), s, tmp_path)
    [case] = result.cases
    search, present = case.turns
    assert {c.name for c in search.checks if c.passed} >= {"rule.from_catalog", "rule.diet", "expect.action"}
    assert search.criteria == ["relevance", "faithfulness", "language", "conversation"]
    assert search.judgement.scores["relevance"].score == 4
    names = [(sc.name, sc.trace_id) for sc in sink.scores]
    assert ("check.rule.from_catalog", search.turn.trace.trace_id) in names
    assert ("judge.relevance", search.turn.trace.trace_id) in names
    judged = next(sc for sc in sink.scores if sc.name == "judge.relevance")
    assert judged.comment == "relevance looks right"
    session = [sc for sc in sink.scores if sc.session_id == "eval-r1-italian-1"]
    assert [sc.name for sc in session] == ["case.passed", "case.cost_usd"] and session[0].value is True
    # the judge's calls are traced in the case's session, as traces named "judge"
    judge_labels = [o[4] for o in sink.opened if o[1] == "judge" and o[4] is not None]
    assert judge_labels and all(label.session_id == "eval-r1-italian-1" for label in judge_labels)
    assert "eval" in sink.labels[0].tags and "case:italian" in sink.labels[0].tags
    # checks that do not apply are not sent
    assert not any(sc.name == "check.rule.full_recipe" and sc.trace_id == search.turn.trace.trace_id for sc in sink.scores)


def test_a_failed_rule_fails_the_case_and_is_scored(tmp_path):
    sink = KeepingSink()
    vegetarian = search_case("veg")
    vegetarian["sessions"][0]["messages"][0]["states"] = {"diet": ["vegetarian"]}  # the hand-written rows are not
    result = go(cases(vegetarian), setup(scripted(*search_replies()), tracer=Tracer(sink)), tmp_path)
    [case] = result.cases
    assert not case.passed and case.failed_rules[0][1].name == "rule.diet"
    diet = next(sc for sc in sink.scores if sc.name == "check.rule.diet")
    assert diet.value is False and "is not vegetarian" in diet.comment
    passed = next(sc for sc in sink.scores if sc.name == "case.passed")
    assert passed.value is False and "rule.diet" in passed.comment


def test_without_tracing(tmp_path):
    """Scenario: Without tracing - the same checks and judgements, kept on the records, nothing sent."""
    s = setup(scripted(*search_replies()), judge=judge_model())
    result = go(cases(search_case()), s, tmp_path)
    search = result.cases[0].turns[0]
    assert search.turn.trace.status == "off"
    assert {sc.name for sc in search.turn.record.scores} >= {"check.rule.diet", "judge.relevance"}
    assert search.judgement.scores["language"].score == 4


# ---------------------------------------------------------------- the cost cap (7.4)


def three_hellos():
    return cases(hello_case("one"), hello_case("two"), hello_case("three"))


def test_the_cap_is_reached(tmp_path):
    """Scenario: The cap is reached - no further case starts, and the cases that did not run are listed."""
    s = setup(scripted(*[hello_reply(cost=0.4) for _ in range(3)]))
    result = go(three_hellos(), s, tmp_path, max_cost=0.75)
    assert [c.id for c in result.cases] == ["one", "two"] and result.not_run == ["three"]
    assert result.capped and result.spent == pytest.approx(0.8)


def test_a_lower_cap(tmp_path):
    """Scenario: A lower cap."""
    s = setup(scripted(*[hello_reply(cost=0.4) for _ in range(3)]))
    result = go(three_hellos(), s, tmp_path, max_cost=0.10)
    assert [c.id for c in result.cases] == ["one"] and result.not_run == ["two", "three"]


def test_the_judge_and_the_calibration_count_in_what_is_spent(tmp_path):
    from tastyai.evals.judge import load_calibration
    from tests.evals_stand_ins import judge_answer
    from tests.traced import costing

    judge = scripted(*[lambda m, f=judge_answer(): costing(f(m), 0.05) for _ in range(30)])
    s = setup(scripted(*[hello_reply(cost=0.01) for _ in range(3)]), judge=judge)
    result = go(three_hellos(), s, tmp_path, max_cost=0.9, examples=load_calibration())
    assert result.calibration is not None and len(result.calibration.results) == 16
    assert result.calibration_cost == pytest.approx(0.8)  # 16 judgements at 0.05
    assert [c.id for c in result.cases] == ["one", "two"]  # 0.8 + 0.06 + 0.06 > 0.9 after "two"
    assert result.cases[0].judge_cost == pytest.approx(0.05)


# ---------------------------------------------------------------- part of the evaluation (7.5)


def test_two_cases(tmp_path):
    """Scenario: Two cases - only those run."""
    chosen = select(three_hellos(), ["three", "one"])
    result = go(chosen, setup(scripted(hello_reply(), hello_reply())), tmp_path)
    assert [c.id for c in result.cases] == ["one", "three"]


def test_without_the_judge(tmp_path):
    """Scenario: Without the judge - no call to the judge's model, no judgement."""
    judge = judge_model()
    s = setup(scripted(*search_replies()), judge=None)
    result = go(cases(search_case()), s, tmp_path)
    assert not result.judged and all(t.judgement is None for t in result.cases[0].turns)
    assert judge.calls == []


def test_an_unknown_case():
    """Scenario: An unknown case - stops before any model call and names the id."""
    with pytest.raises(CasesError, match="no case has the id nope"):
        select(three_hellos(), ["one", "nope"])


def test_tools_that_cannot_start_stop_the_run(tmp_path):
    from tastyai.agents.tools import ToolsUnavailable

    with pytest.raises(ToolsUnavailable):
        go(three_hellos(), setup(scripted(), opener=Opener(fail_to_start=True)), tmp_path)
