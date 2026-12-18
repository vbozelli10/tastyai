"""The report, the comparison with the baseline and the baseline (add-evaluation-suite, tasks 8.x; design D12, D13)."""

from __future__ import annotations

import json

import pytest

from tastyai.evals import report as R
from tastyai.evals.runner import run_cases
from tests.evals_stand_ins import (
    cases,
    hello_case,
    hello_reply,
    illustrator_factory,
    judge_model,
    search_case,
    search_replies,
    setup,
)
from tests.scripted import run, scripted


def go(case_list, s, tmp_path, **options):
    return run(run_cases(case_list, s, run_id="r1", run_dir=tmp_path, **options))


META = {"git_sha": "abc1234", "git_clean": True, "models": {"assistant": "scripted", "judge": "scripted-judge"}}


def write(result, tmp_path, baseline=None):
    scores = {c.id: R.case_scores(c) for c in result.cases}
    comparison = R.compare(scores, baseline, judge_usable=R.judge_usable(result, scores), complete=not result.capped)
    return R.write(result, comparison, META, tmp_path / "report")


# ---------------------------------------------------------------- the report (8.1)


def test_reading_a_failure(tmp_path):
    """Scenario: Reading a failure - the case, the turn, the message, the check and why."""
    vegetarian = search_case("veg")
    vegetarian["sessions"][0]["messages"][0]["states"] = {"diet": ["vegetarian"]}
    result = go(cases(vegetarian), setup(scripted(*search_replies())), tmp_path)
    json_path, md_path = write(result, tmp_path)
    page = md_path.read_text()
    failures = page.split("## Failed rules")[1].split("##")[0]
    assert "| veg | 1.1 | a low-carb Italian dinner | rule.diet |" in failures and "is not vegetarian" in failures
    data = json.loads(json_path.read_text())
    assert data["verdict"] == "regression"
    [turn] = [t for t in data["cases"][0]["turns"] if t["turn"] == "1.1"]
    [diet] = [c for c in turn["checks"] if c["name"] == "rule.diet"]
    assert diet["passed"] is False and "is not vegetarian" in diet["reason"]
    assert turn["message"] == "a low-carb Italian dinner" and turn["recipe_ids"]


def test_the_cost_of_a_run(tmp_path):
    """Scenario: The cost of a run - split into the assistant's calls, the judge's calls and the images."""
    from tests.evals_stand_ins import judge_answer
    from tests.traced import costing

    judge = scripted(*[lambda m, f=judge_answer(): costing(f(m), 0.002) for _ in range(30)])
    s = setup(scripted(*search_replies(cost=0.001)), judge=judge, illustrator=illustrator_factory())
    result = go(cases(search_case("pictured", image=True)), s, tmp_path)
    json_path, md_path = write(result, tmp_path)
    cost = json.loads(json_path.read_text())["totals"]["cost"]
    assert cost["images"] == pytest.approx(0.008)
    assert cost["judge"] == pytest.approx(0.004)  # two turns judged
    assert cost["assistant"] == pytest.approx(0.003)  # three orchestrator answers; the scripted search reports none
    assert cost["total"] == pytest.approx(0.015)
    assert "assistant $0.0030, judge $0.0040, images $0.0080" in md_path.read_text()


def test_the_report_holds_the_judgements_and_the_run(tmp_path):
    result = go(cases(search_case()), setup(scripted(*search_replies()), judge=judge_model()), tmp_path)
    json_path, md_path = write(result, tmp_path)
    data = json.loads(json_path.read_text())
    assert data["run"]["git_sha"] == "abc1234" and data["run"]["models"]["judge"] == "scripted-judge"
    turn = data["cases"][0]["turns"][0]
    assert turn["judgements"]["relevance"] == {"score": 4, "reason": "relevance looks right"}
    assert data["totals"]["means"]["relevance"] == 4.0
    assert "- relevance: 4: relevance looks right" in md_path.read_text()


def test_a_missing_judgement_is_written_as_missing(tmp_path):
    judge = scripted(*[ConnectionError("down")] * 10)
    result = go(cases(hello_case("hi")), setup(scripted(hello_reply()), judge=judge), tmp_path)
    json_path, _ = write(result, tmp_path)
    turn = json.loads(json_path.read_text())["cases"][0]["turns"][0]
    assert turn["judgements"] == {"language": "missing", "conversation": "missing"}
    assert "ModelCallError" in turn["judge_error"]


def test_the_line_of_a_case(tmp_path):
    result = go(cases(search_case()), setup(scripted(*search_replies()), judge=judge_model()), tmp_path)
    line = R.case_line(result.cases[0])
    assert line.startswith("✓ italian  2 turns  rules ") and "judge 4.0" in line and line.endswith("s")


# ---------------------------------------------------------------- the comparison (8.3)


def scores(expect_passed: int, expect_total: int = 50, means: float = 4.2, cost: float = 0.01, rules_failed: int = 0,
           missing: int = 0):  # fmt: skip
    """The scores of one case: `expect_passed` of `expect_total` checks over 10 turns, every criterion at `means`."""
    turns = {}
    for n in range(expect_total):
        turns.setdefault(f"1.{n // 5 + 1}", {})[f"expect.c{n % 5}"] = n < expect_passed
    return {
        "expect": turns,
        "judge": {c: [means * 10, 10] for c in R.CRITERIA},
        "missing": missing,
        "asked": 40,
        "rules_failed": rules_failed,
        "cost": cost,
    }


BASE = {"cases": {i: scores(45) for i in ("a", "b", "c", "d", "e")}}


def with_relevance(s, value):
    s["judge"]["relevance"] = [value * 10, 10]
    return s


TABLE = [
    # name, run, judge usable, regression, words in what is worse
    ("no change", {i: scores(44, means=4.1) for i in "abcde"}, True, False, []),  # 2 points, 0.1 lower
    ("a worse prompt", {i: with_relevance(scores(45), 3.6) for i in "abcde"}, True, True, ["relevance", "3.60", "4.20"]),
    ("a worse prompt, judge untrusted", {i: with_relevance(scores(45), 3.6) for i in "abcde"}, False, False, []),
    ("exactly 0.3 lower", {i: with_relevance(scores(45), 3.9) for i in "abcde"}, True, False, []),
    ("a more expensive run", {i: scores(45, cost=0.013) for i in "abcde"}, True, True, ["cost", "30% higher"]),
    ("25% more is allowed", {i: scores(45, cost=0.0125) for i in "abcde"}, True, False, []),
    ("expected behaviour 12 points lower", {i: scores(39) for i in "abcde"}, True, True, ["expected behaviour", "12.0 points"]),
    ("a rule failed", {"a": scores(45, rules_failed=1), **{i: scores(45) for i in "bcde"}}, True, True, ["1 rule check failed"]),
]  # fmt: skip


@pytest.mark.parametrize("name,run_scores,usable,regression,words", TABLE, ids=[t[0] for t in TABLE])
def test_the_comparison(name, run_scores, usable, regression, words):
    """Scenarios: No change; A worse prompt; A more expensive run."""
    result = R.compare(run_scores, BASE, judge_usable=usable, complete=True)
    assert result.regression is regression, result.worse
    text = " ".join(result.worse)
    assert all(word in text for word in words), text
    assert result.whole and result.compared == list("abcde")


def test_some_cases():
    """Scenario: Some cases - compared with the baseline of those 3 cases only."""
    base = {"cases": {**{i: scores(45, cost=0.01) for i in "abc"}, "d": scores(10, cost=0.5), "e": scores(10, means=1.0)}}
    run_scores = {i: scores(45, cost=0.01) for i in "abc"}
    result = R.compare(run_scores, base, judge_usable=True, complete=True)
    assert not result.regression and result.compared == ["a", "b", "c"]
    assert result.cost == (pytest.approx(0.03), pytest.approx(0.03)) and result.expect == (90.0, 90.0)


def test_flips_are_named():
    """Scenario: Flips are named - listed, and no regression for them."""
    run_scores = {i: scores(45) for i in "abcde"}
    run_scores["a"]["expect"]["1.1"]["expect.c0"] = False  # passed in the baseline
    run_scores["b"]["expect"]["1.10"]["expect.c4"] = True  # failed in the baseline
    result = R.compare(run_scores, BASE, judge_usable=True, complete=True)
    assert not result.regression
    assert [str(f) for f in result.flips] == [
        "a turn 1.1: expect.c0 passed, now fails",
        "b turn 1.10: expect.c4 failed, now passes",
    ]


def test_a_new_case_is_not_compared():
    run_scores = {"a": scores(45), "z": scores(0, cost=9.0)}
    result = R.compare(run_scores, BASE, judge_usable=True, complete=True)
    assert result.new == ["z"] and result.compared == ["a"] and not result.regression


def test_an_incomplete_run_counts_only_its_rules():
    run_scores = {i: scores(10, cost=1.0) for i in "ab"}
    run_scores["a"]["expect"]["1.1"]["expect.c0"] = False
    result = R.compare(run_scores, BASE, judge_usable=True, complete=False)
    assert not result.regression and not result.whole and "incomplete" in result.note
    assert R.compare({"a": scores(45, rules_failed=2)}, BASE, judge_usable=True, complete=False).regression


def test_no_baseline():
    result = R.compare({"a": scores(45)}, None, judge_usable=True, complete=True)
    assert not result.regression and "no baseline" in result.note


def test_too_many_missing_judgements_leave_the_judge_out(tmp_path):
    result = go(cases(search_case()), setup(scripted(*search_replies()), judge=judge_model()), tmp_path)
    s = {c.id: R.case_scores(c) for c in result.cases}
    assert not R.judge_usable(result, s)  # no calibration ran
    from tastyai.evals.judge import Calibration, ExampleResult

    result.calibration = Calibration([ExampleResult("x", "relevance", (4, 5), 5, "fine")] * 16)
    assert R.judge_usable(result, s)
    s["italian"]["missing"] = s["italian"]["asked"]
    assert not R.judge_usable(result, s)


# ---------------------------------------------------------------- the baseline (8.4)


def test_asked_after_a_good_run(tmp_path):
    """Scenario: Asked after a good run - the baseline is replaced."""
    result = go(cases(search_case(), hello_case("hi")), setup(scripted(*search_replies(), hello_reply())), tmp_path)
    s = {c.id: R.case_scores(c) for c in result.cases}
    path = tmp_path / "baseline.json"
    path.write_text("{}")
    written, why = R.write_baseline(result, s, ["italian", "hi"], META, path)
    assert written and why == f"wrote {path}"
    data = R.load_baseline(path)
    assert set(data["cases"]) == {"italian", "hi"} and data["git_sha"] == "abc1234"
    assert data["cases"]["italian"]["expect"]["1.1"]["expect.action"] is True
    assert R.compare(s, data, judge_usable=False, complete=True).regression is False


def test_asked_after_a_partial_run(tmp_path):
    """Scenario: Asked after a partial run - left as it is, and why."""
    result = go(cases(hello_case("hi")), setup(scripted(hello_reply())), tmp_path)
    s = {c.id: R.case_scores(c) for c in result.cases}
    path = tmp_path / "baseline.json"
    path.write_text('{"cases": {}}')
    written, why = R.write_baseline(result, s, ["hi", "two", "three"], META, path)
    assert not written and why == "the run did not hold every case (1 of 3 ran)"
    assert path.read_text() == '{"cases": {}}'


def test_not_written_after_a_failed_rule(tmp_path):
    vegetarian = search_case("veg")
    vegetarian["sessions"][0]["messages"][0]["states"] = {"diet": ["vegetarian"]}
    result = go(cases(vegetarian), setup(scripted(*search_replies())), tmp_path)
    s = {c.id: R.case_scores(c) for c in result.cases}
    written, why = R.write_baseline(result, s, ["veg"], META, tmp_path / "baseline.json")
    assert not written and why == "1 rule check failed" and not (tmp_path / "baseline.json").exists()
