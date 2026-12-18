"""The judge and its calibration (add-evaluation-suite, tasks 5.x; design D8, D9, D10)."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from tastyai.agents import prompts, render, tracing
from tastyai.agents.tracing import TraceLabels, Tracer
from tastyai.evals import judge as J
from tastyai.evals.cases import Constraints
from tests.scripted import call, scripted
from tests.test_evals_checks import ROWS, case, ctx, present, suggestions, turn


def answer(**scores):
    """A judge reply: {criterion: score} or {criterion: (score, reason)}."""
    args = {}
    for c, value in scores.items():
        score, reason = value if isinstance(value, tuple) else (value, f"why {c} is {value}")
        args[c] = {"reason": reason, "score": score}
    return call(J.TOOL_NAME, **args)


def item(criteria=("relevance", "faithfulness", "language", "conversation"), **over):
    values = dict(
        about="a low-carb dinner", stated=Constraints(diet=("low_carb",)), history=[], message="a low-carb dinner",
        reply=suggestions(ROWS[0])[1], recipes=[ROWS[0]], criteria=list(criteria),
    )
    values.update(over)
    return J.JudgeInput(**values)


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- the output (5.1)


@pytest.mark.parametrize("bad", [{"reason": "x", "score": 0}, {"reason": "x", "score": 6}, {"reason": "", "score": 3}])
def test_a_score_outside_1_to_5_or_without_a_reason_is_refused(bad):
    with pytest.raises(ValidationError):
        J.Score.model_validate(bad)


def test_the_record_asks_for_each_criterion_with_the_reason_first():
    record = J.record_for(["language", "conversation"])
    schema = record.model_json_schema()
    assert schema["required"] == ["language", "conversation"]
    assert list(J.Score.model_json_schema()["properties"]) == ["reason", "score"]
    with pytest.raises(ValidationError):
        record.model_validate({"language": {"reason": "fine", "score": 4}})  # conversation is missing


# ---------------------------------------------------------------- what the judge is shown (5.2)


def test_what_the_judge_is_shown():
    long = "x" * 3000
    messages = J.messages_for(item(history=[("first message", long)]))
    system, human = messages[0].content, messages[1].content
    assert "relevance:" in system and "faithfulness:" in system
    assert "a low-carb dinner" in human and "low-carb" in human
    assert "Chicken Parmesan Skillet" in human and '"total_minutes": 20' in human
    assert "x" * 1500 + " [...]" in human and "x" * 1501 not in human  # earlier turns cut to 1,500 characters
    for prompt in (prompts.ORCHESTRATOR_SYSTEM, prompts.REPLY_SYSTEM, prompts.COMPARISON_REPLY_SYSTEM):
        assert prompt[:80] not in system + human  # never the assistant's prompts
    assert "rule." not in human and "expect." not in human  # never what the checks found


def test_a_claim_the_recipe_does_not_support():
    """Scenario: A claim the recipe does not support - the judge is shown the catalog time with the reply."""
    _, reply = suggestions(ROWS[1], opening="It is ready in 10 minutes!")
    c = ctx(turn(rows=[ROWS[1]], reply=reply))
    human = J.messages_for(J.input_for(c, []))[1].content
    assert "ready in 10 minutes" in human and '"total_minutes": 45' in human


def test_the_presented_recipe_is_shown_in_full():
    c = ctx(present(ROWS[0]), presented_id="rnlg-1")
    human = J.messages_for(J.input_for(c, []))[1].content
    assert "Brown the chicken for 10 min." in human


def test_unknown_values_are_shown_as_unknown():
    facts = J.facts(ROWS[4])
    assert facts["total_minutes"] == "unknown" and facts["kcal"] == "unknown"


# ---------------------------------------------------------------- which criteria (5.3)


def test_a_greeting():
    """Scenario: A greeting - judged on language and conversation only."""
    assert J.criteria_for(ctx(turn(action="answer", reply="Hello! How can I help?"))) == ["language", "conversation"]


def test_a_comparison():
    """Scenario: A comparison - faithfulness, language and conversation."""
    t = turn(action="compare", reply="x", compared=("rnlg-1", "rnlg-4"))
    assert J.criteria_for(ctx(t)) == ["faithfulness", "language", "conversation"]


def test_a_search_and_a_presented_recipe():
    assert J.criteria_for(ctx(turn(rows=[ROWS[0]]))) == ["relevance", "faithfulness", "language", "conversation"]
    assert J.criteria_for(ctx(present(ROWS[0]), presented_id="rnlg-1")) == ["faithfulness", "language", "conversation"]


def test_a_message_can_leave_criteria_out():
    c = case({"skip_judge": ["relevance", "conversation"]})
    assert J.criteria_for(ctx(turn(rows=[ROWS[0]]), c)) == ["faithfulness", "language"]


# ---------------------------------------------------------------- judging (5.4)


def test_a_good_answer():
    model = scripted(answer(relevance=5, faithfulness=4, language=5, conversation=(4, "short and clear")))
    judgement = run(J.judge(model, item()))
    assert judgement.scores["relevance"].score == 5
    assert judgement.scores["conversation"].reason == "short and clear"
    assert judgement.missing == 0 and len(model.calls) == 1
    assert model.bound_tools == [[J.TOOL_NAME]]


def test_a_retry_after_an_invalid_answer():
    model = scripted(answer(language=7, conversation=4), answer(language=5, conversation=4))
    judgement = run(J.judge(model, item(["language", "conversation"])))
    assert judgement.scores["language"].score == 5 and len(model.calls) == 2
    assert "not valid" in model.calls[1][-1].content


def test_a_judgement_missing_after_two_invalid_answers():
    model = scripted(answer(language=4), answer(language=4))  # conversation left out twice
    judgement = run(J.judge(model, item(["language", "conversation"])))
    assert judgement.scores == {"language": None, "conversation": None}
    assert judgement.missing == 2 and "StructuredOutputError" in judgement.error


def test_the_judge_cannot_be_reached():
    """Scenario: The judge cannot be reached - the judgements are missing, never low."""
    model = scripted(ConnectionError("down"), ConnectionError("down"))
    judgement = run(J.judge(model, item(["language", "conversation"])))
    assert judgement.missing == 2 and "ModelCallError" in judgement.error


def test_no_criteria_makes_no_call():
    model = scripted()
    assert run(J.judge(model, item([]))).scores == {}


def test_the_judge_call_is_recorded_with_its_label():
    model = scripted(answer(language=5, conversation=5))
    tracer = Tracer()

    async def go():
        with tracer.turn("judge", TraceLabels(session_id="s")) as root:
            await J.judge(model, item(["language", "conversation"]))
        return root

    root = run(go())
    assert [r.name for r in root.find("model")] == ["judge"]
    assert root.usage().model_calls == 1


def test_the_judge_model_is_set_from_the_environment(monkeypatch):
    monkeypatch.delenv("TASTYAI_JUDGE_MODEL", raising=False)
    assert J.judge_model_name() == "openai/gpt-6-luna"
    monkeypatch.setenv("TASTYAI_JUDGE_MODEL", "google/gemini-3.5-flash")
    assert J.judge_model_name() == "google/gemini-3.5-flash"
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-real")
    model = J.make_judge_model()
    assert model.model_name == "google/gemini-3.5-flash" and model.temperature == 0.0 and model.max_tokens == 900


# ---------------------------------------------------------------- another family (5.5)


def test_another_family():
    """Scenario: Another family."""
    assert J.same_family("anthropic/claude-sonnet-5.5", "anthropic/claude-haiku-5.5")
    assert not J.same_family("openai/gpt-6-luna", "anthropic/claude-haiku-5.5")


# ---------------------------------------------------------------- calibration (5.6, 5.7)


@pytest.fixture(scope="module")
def examples():
    return J.load_calibration()


def test_the_calibration_file(examples):
    assert len(examples) == 16 and len({e.id for e in examples}) == 16
    for criterion in ("relevance", "faithfulness", "language", "conversation"):
        mine = [e for e in examples if e.criterion == criterion]
        assert len(mine) == 4
        assert sorted(e.band for e in mine) == [(1, 2), (1, 2), (4, 5), (4, 5)]
    assert all(e.criterion in e.judged for e in examples)


def scores_for(examples, misses: int):
    """Judge replies for the examples: in band, except the first `misses`, which land just outside."""
    replies = []
    for n, e in enumerate(examples):
        score = 3 if n < misses else e.band[0]  # 3 is outside both bands
        replies.append(answer(**{c: (score if c == e.criterion else 4) for c in e.judged}))
    return replies


def test_a_calibrated_judge(examples):
    """Scenario: A calibrated judge - 15 of 16 in band."""
    calibration = run(J.calibrate(scripted(*scores_for(examples, 1)), examples))
    assert (calibration.in_band, calibration.needed, calibration.trusted) == (15, 14, True)
    assert calibration.as_dict()["in_band"] == 15


def test_a_judge_that_disagrees(examples):
    """Scenario: A judge that disagrees - 12 of 16 in band."""
    calibration = run(J.calibrate(scripted(*scores_for(examples, 4)), examples))
    assert (calibration.in_band, calibration.trusted) == (12, False)


def test_a_bad_reply_scored_high(examples):
    """Scenario: A bad reply scored high - pasta for a low-carb request, relevance 4."""
    pasta = next(e for e in examples if e.id == "relevance-bad-pasta-for-low-carb")
    assert "Baked Ziti" in pasta.reply
    calibration = run(J.calibrate(scripted(answer(**{c: 4 for c in pasta.judged})), [pasta]))
    assert calibration.results[0].score == 4 and not calibration.results[0].in_band


def test_a_missing_judgement_is_out_of_band(examples):
    calibration = run(J.calibrate(scripted(ConnectionError("x"), ConnectionError("x")), examples[:1]))
    assert calibration.results[0].score is None and not calibration.results[0].in_band
    assert not calibration.trusted


def test_an_example_whose_criterion_is_not_judged_is_refused(tmp_path):
    path = tmp_path / "calibration.yaml"
    path.write_text(
        "examples:\n  - {id: a, criterion: relevance, band: [4, 5], about: x, say: y, reply: z, judged: [language]}\n"
    )
    with pytest.raises(ValueError, match="not judged"):
        J.load_calibration(path)


def test_render_is_untouched_by_the_judge():
    assert render.full_recipe(ROWS[0]).startswith("Chicken Parmesan Skillet")
    assert tracing.current() is None
