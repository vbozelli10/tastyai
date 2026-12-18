"""The report of a run, its comparison with the baseline, and the baseline itself (add-evaluation-suite D12, D13).

The comparison works on the scores of each case (`case_scores`), the same shape the
baseline keeps, so a run is compared with the baseline over the cases it ran only.
No key is ever written: the report holds model names, never the environment.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tastyai.data import settings as S
from tastyai.evals.rubrics import RUBRICS
from tastyai.evals.runner import CaseRun, RunResult, TurnRun

BASELINE_FILE = S.EVALS_DIR / "baseline.json"
CRITERIA = tuple(RUBRICS)  # relevance, faithfulness, language, conversation


# ---------------------------------------------------------------------- the scores of a case


def turn_key(turn: TurnRun) -> str:
    return f"{turn.session}.{turn.number}"


def case_scores(case: CaseRun) -> dict[str, Any]:
    """What the comparison and the baseline need of one case."""
    expect: dict[str, dict[str, bool]] = {}
    judge: dict[str, list[float]] = {}
    missing = asked = 0
    for t in case.turns:
        expect[turn_key(t)] = {c.name: c.passed for c in t.checks if c.kind == "expect" and c.passed is not None}
        if t.judgement is None:
            continue
        for criterion, score in t.judgement.scores.items():
            asked += 1
            if score is None:
                missing += 1
            else:
                total = judge.setdefault(criterion, [0, 0])
                total[0] += score.score
                total[1] += 1
    return {
        "expect": expect,
        "judge": judge,  # criterion: [sum, count]
        "missing": missing,
        "asked": asked,
        "rules_failed": len(case.failed_rules),
        "cost": round(case.cost, 6),
    }


def expect_rate(cases: list[dict[str, Any]]) -> float | None:
    """The share of expected-behaviour checks that passed, in percent; None when there were none."""
    results = [passed for c in cases for checks in c["expect"].values() for passed in checks.values()]
    return 100.0 * sum(results) / len(results) if results else None


def mean(cases: list[dict[str, Any]], criterion: str) -> float | None:
    total = sum(c["judge"].get(criterion, [0, 0])[0] for c in cases)
    count = sum(c["judge"].get(criterion, [0, 0])[1] for c in cases)
    return total / count if count else None


def missing_share(cases: list[dict[str, Any]]) -> float:
    asked = sum(c["asked"] for c in cases)
    return sum(c["missing"] for c in cases) / asked if asked else 0.0


# ---------------------------------------------------------------------- the comparison (D13)


@dataclass(frozen=True)
class Flip:
    case: str
    turn: str
    check: str
    before: bool
    now: bool

    def __str__(self) -> str:
        change = "passed, now fails" if self.before else "failed, now passes"
        return f"{self.case} turn {self.turn}: {self.check} {change}"


@dataclass
class Comparison:
    regression: bool
    worse: list[str]  # what made it a regression, one line each
    flips: list[Flip] = field(default_factory=list)
    compared: list[str] = field(default_factory=list)  # the cases in both the run and the baseline
    new: list[str] = field(default_factory=list)  # the cases the baseline does not have
    whole: bool = True  # False: an incomplete run, or no baseline; only the rules counted
    note: str = ""
    expect: tuple[float | None, float | None] = (None, None)  # (run, baseline)
    means: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    cost: tuple[float, float] = (0.0, 0.0)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["flips"] = [asdict(f) for f in self.flips]
        return data


def _drop(before: float | None, now: float | None) -> float:
    return round(before - now, 6) if before is not None and now is not None else 0.0


def compare(
    run: dict[str, dict[str, Any]], baseline: dict[str, Any] | None, *, judge_usable: bool, complete: bool
) -> Comparison:
    """Whether a run is a regression against the baseline, over the cases of the run (D13)."""
    worse: list[str] = []
    failed = sum(c["rules_failed"] for c in run.values())
    if failed:
        worse.append(f"{failed} rule check{'s' if failed != 1 else ''} failed")
    base = (baseline or {}).get("cases", {})
    compared = [i for i in run if i in base]
    new = [i for i in run if i not in base]
    flips = [
        Flip(i, turn, check, before, run[i]["expect"][turn][check])
        for i in compared
        for turn, checks in base[i]["expect"].items()
        if turn in run[i]["expect"]
        for check, before in checks.items()
        if check in run[i]["expect"][turn] and run[i]["expect"][turn][check] != before
    ]
    result = Comparison(regression=bool(worse), worse=worse, flips=flips, compared=compared, new=new)
    if baseline is None:
        result.whole, result.note = False, "no baseline: only the rules counted"
        return result
    if not complete:
        result.whole, result.note = False, "the run is incomplete: only the rules counted"
        return result
    if not compared:
        result.whole, result.note = False, "no case of the run is in the baseline"
        return result
    now_cases, base_cases = [run[i] for i in compared], [base[i] for i in compared]
    result.expect = (expect_rate(now_cases), expect_rate(base_cases))
    drop = _drop(result.expect[1], result.expect[0])
    if drop > S.REGRESSION_EXPECT_POINTS:
        worse.append(
            f"expected behaviour: {result.expect[0]:.1f}% of checks passed against {result.expect[1]:.1f}%, "
            f"{drop:.1f} points lower"
        )
    for criterion in CRITERIA:
        result.means[criterion] = (mean(now_cases, criterion), mean(base_cases, criterion))
        drop = _drop(result.means[criterion][1], result.means[criterion][0])
        if judge_usable and drop > S.REGRESSION_JUDGE_DROP:
            now, before = result.means[criterion]
            worse.append(f"{criterion}: mean {now:.2f} against {before:.2f}, {drop:.2f} lower")
    if not judge_usable:
        result.note = "the judge's means were not compared: it is not trusted, too many judgements are missing, or it did not run"
    result.cost = (sum(c["cost"] for c in now_cases), sum(c["cost"] for c in base_cases))
    now, before = result.cost
    if before > 0 and now > before * (1 + S.REGRESSION_COST_RISE) + 1e-9:
        worse.append(f"cost: ${now:.4f} against ${before:.4f}, {100 * (now / before - 1):.0f}% higher")
    result.regression = bool(worse)
    return result


def judge_usable(run: RunResult, scores: dict[str, dict[str, Any]]) -> bool:
    """A trusted judge, with at most a tenth of its judgements missing (D10, D13)."""
    return (
        run.judged
        and run.calibration is not None
        and run.calibration.trusted
        and missing_share(list(scores.values())) <= S.JUDGE_MAX_MISSING_SHARE
    )


# ---------------------------------------------------------------------- the baseline


def load_baseline(path: Path = BASELINE_FILE) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_baseline(
    run: RunResult, scores: dict[str, dict[str, Any]], all_ids: list[str], meta: dict[str, Any], path: Path = BASELINE_FILE
) -> tuple[bool, str]:
    """Replace the baseline with this run, only after a complete run of every case with no failed rule (D13)."""
    missing = [i for i in all_ids if i not in scores]
    if run.capped or missing:
        return False, f"the run did not hold every case ({len(scores)} of {len(all_ids)} ran)"
    broken = [c.id for c in run.cases if c.error]
    if broken:
        return False, f"{len(broken)} case{'s' if len(broken) != 1 else ''} could not finish: {', '.join(broken)}"
    failed = sum(s["rules_failed"] for s in scores.values())
    if failed:
        return False, f"{failed} rule check{'s' if failed != 1 else ''} failed"
    data = {
        "run_id": run.run_id,
        "git_sha": meta.get("git_sha", ""),
        "models": meta.get("models", {}),
        "judge_trusted": bool(run.calibration and run.calibration.trusted),
        "cases": {i: {k: v for k, v in s.items() if k != "rules_failed"} for i, s in scores.items()},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return True, f"wrote {path}"


# ---------------------------------------------------------------------- the report (D12)


def _turn(t: TurnRun) -> dict[str, Any]:
    judgements: dict[str, Any] = {}
    if t.judgement is not None:
        for criterion, score in t.judgement.scores.items():
            judgements[criterion] = {"score": score.score, "reason": score.reason} if score else "missing"
    return {
        "turn": turn_key(t),
        "message": t.say,
        "reply": t.turn.reply,
        "action": t.turn.action,
        "recipe_ids": t.context.shown_ids,
        "presented": t.context.presented_id,
        "usage": asdict(t.turn.usage),
        "trace_id": t.turn.trace.trace_id,
        "checks": [c.as_dict() for c in t.checks],
        "judgements": judgements,
        "judge_error": t.judgement.error if t.judgement is not None else "",
    }


def _counts(cases: list[CaseRun], kind: str) -> tuple[int, int]:
    results = [c.passed for case in cases for t in case.turns for c in t.checks if c.kind == kind and c.passed is not None]
    return sum(results), len(results)


def totals(run: RunResult, scores: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rules = _counts(run.cases, "rule")
    expect = _counts(run.cases, "expect")
    values = list(scores.values())
    return {
        "cases_passed": sum(c.passed for c in run.cases),
        "cases": len(run.cases),
        "rules": {"passed": rules[0], "total": rules[1]},
        "expect": {"passed": expect[0], "total": expect[1], "rate": expect_rate(values)},
        "means": {c: mean(values, c) for c in CRITERIA},
        "judge_missing_share": missing_share(values),
        "cost": {
            "assistant": round(sum(c.assistant_cost for c in run.cases), 6),
            "judge": round(sum(c.judge_cost for c in run.cases), 6),
            "images": round(sum(c.image_cost for c in run.cases), 6),
            "calibration": round(run.calibration_cost, 6),
            "total": round(run.spent, 6),
            "complete": all(c.cost_complete for c in run.cases),
        },
        "seconds": round(sum(c.seconds for c in run.cases), 1),
    }


def build(run: RunResult, comparison: Comparison, meta: dict[str, Any]) -> dict[str, Any]:
    scores = {c.id: case_scores(c) for c in run.cases}
    return {
        "run": {
            "id": run.run_id,
            "time": meta.get("time") or datetime.now(UTC).isoformat(timespec="seconds"),
            "git_sha": meta.get("git_sha", ""),
            "git_clean": meta.get("git_clean"),
            "models": meta.get("models", {}),
            "judged": run.judged,
            "calibration": run.calibration.as_dict() if run.calibration else None,
            "judge_trusted": bool(run.calibration and run.calibration.trusted),
            "max_cost": run.max_cost,
            "cases_asked": meta.get("cases_asked", [c.id for c in run.cases] + run.not_run),
            "cases_run": [c.id for c in run.cases],
            "not_run": run.not_run,
            "incomplete": run.capped,
            "traced": meta.get("traced", False),
            "warnings": list(meta.get("warnings", [])),
        },
        "verdict": "regression" if comparison.regression else "passed",
        "cases": [
            {
                "id": c.id,
                "passed": c.passed,
                "error": c.error,
                "sessions": c.sessions,
                "cost": {"assistant": c.assistant_cost, "judge": c.judge_cost, "images": c.image_cost, "total": c.cost},
                "cost_complete": c.cost_complete,
                "seconds": round(c.seconds, 1),
                "turns": [_turn(t) for t in c.turns],
            }
            for c in run.cases
        ],
        "totals": totals(run, scores),
        "comparison": comparison.as_dict(),
    }


def _fmt(value: float | None, digits: int = 2) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def markdown(report: dict[str, Any], run: RunResult) -> str:
    r, t, comp = report["run"], report["totals"], report["comparison"]
    lines = [f"# Evaluation {r['id']}", ""]
    verdict = "**Regression**" if report["verdict"] == "regression" else "**Passed**"
    if r["incomplete"]:
        verdict += f" (incomplete: the cost cap stopped the run; not run: {', '.join(r['not_run'])})"
    lines += [f"Verdict: {verdict}", ""]
    lines += [f"> Warning: {w}" for w in r["warnings"]] + ([""] if r["warnings"] else [])
    if comp["note"]:
        lines += [f"_{comp['note']}_", ""]
    if comp["worse"]:
        lines += ["## What is worse", ""] + [f"- {w}" for w in comp["worse"]] + [""]
    failed = [(c, t_, k) for c in run.cases for t_ in c.turns for k in t_.checks if k.kind == "rule" and k.passed is False]
    if failed:
        lines += ["## Failed rules", "", "| Case | Turn | Message | Check | Why |", "|---|---|---|---|---|"]
        lines += [f"| {c.id} | {turn_key(t_)} | {_cell(t_.say)} | {k.name} | {_cell(k.reason)} |" for c, t_, k in failed]
        lines.append("")
    broken = [c for c in run.cases if c.error]
    if broken:
        lines += ["## Cases that could not finish", ""] + [f"- {c.id}: {c.error}" for c in broken] + [""]
    if comp["flips"]:
        lines += ["## Flips", ""] + [f"- {Flip(**f)}" for f in comp["flips"]] + [""]
    if comp["new"]:
        lines += [f"New cases, not compared: {', '.join(comp['new'])}", ""]
    rate_now, rate_before = comp["expect"]
    lines += ["## Scores", "", "| | This run | Baseline |", "|---|---|---|"]
    lines.append(f"| rules passed | {t['rules']['passed']}/{t['rules']['total']} | |")
    lines.append(
        f"| expected behaviour | {t['expect']['passed']}/{t['expect']['total']} ({_fmt(t['expect']['rate'], 1)}%) "
        f"| {_fmt(rate_before, 1)}% |"
    )
    for criterion in CRITERIA:
        before = comp["means"].get(criterion, (None, None))[1]
        lines.append(f"| {criterion} | {_fmt(t['means'][criterion])} | {_fmt(before)} |")
    calibration = r["calibration"]
    if calibration:
        trusted = "trusted" if r["judge_trusted"] else "not trusted"
        lines.append(f"| judge calibration | {calibration['in_band']}/{calibration['examples']} ({trusted}) | |")
    cost = t["cost"]
    lower = "" if cost["complete"] else " (at least: some calls reported no cost)"
    spent = (
        f"${cost['total']:.4f}{lower}: assistant ${cost['assistant']:.4f}, judge ${cost['judge']:.4f}, "
        f"images ${cost['images']:.4f}, calibration ${cost['calibration']:.4f}."
    )
    if comp["whole"]:
        spent += f" The same cases: ${comp['cost'][0]:.4f} against ${comp['cost'][1]:.4f} in the baseline."
    changes = "" if r["git_clean"] in (None, True) else " (with changes not committed)"
    models = ", ".join(f"{k} {v}" for k, v in r["models"].items())
    lines += ["", "## Cost", "", spent, "", f"Models: {models}. Code: {r['git_sha']}{changes}. {t['seconds']} s.", ""]
    for case in report["cases"]:
        mark = "✓" if case["passed"] else "✗"
        lines += [f"## {mark} {case['id']}", "", f"${case['cost']['total']:.4f}, {case['seconds']} s", ""]
        for turn in case["turns"]:
            failed_checks = [c for c in turn["checks"] if c["passed"] is False]
            lines += [f"**{turn['turn']}** {turn['message']} → `{turn['action']}`", ""]
            lines += [f"> {line}" for line in turn["reply"].splitlines() or [""]] + [""]
            if failed_checks:
                lines += [f"- ✗ {c['name']}: {c['reason']}" for c in failed_checks]
            passed = sum(1 for c in turn["checks"] if c["passed"])
            lines.append(f"- checks passed: {passed}/{sum(1 for c in turn['checks'] if c['passed'] is not None)}")
            for criterion, j in turn["judgements"].items():
                lines.append(f"- {criterion}: " + ("missing" if j == "missing" else f"{j['score']}: {j['reason']}"))
            lines.append("")
    return "\n".join(lines)


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def write(run: RunResult, comparison: Comparison, meta: dict[str, Any], folder: Path) -> tuple[Path, Path]:
    """Write report.json and report.md in the run's folder."""
    folder.mkdir(parents=True, exist_ok=True)
    report = build(run, comparison, meta)
    json_path, md_path = folder / "report.json", folder / "report.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    md_path.write_text(markdown(report, run), encoding="utf-8")
    return json_path, md_path


# ---------------------------------------------------------------------- one line per case (D15)


def case_line(case: CaseRun) -> str:
    rules = [c.passed for t in case.turns for c in t.checks if c.kind == "rule" and c.passed is not None]
    expect = [c.passed for t in case.turns for c in t.checks if c.kind == "expect" and c.passed is not None]
    scores = [s.score for t in case.turns if t.judgement for s in t.judgement.scores.values() if s is not None]
    judge = f"  judge {sum(scores) / len(scores):.1f}" if scores else ""
    mark = "✓" if case.passed else "✗"
    error = f"  ({case.error})" if case.error else ""
    return (
        f"{mark} {case.id}  {len(case.turns)} turns  rules {sum(rules)}/{len(rules)}  expect {sum(expect)}/{len(expect)}"
        f"{judge}  ${case.cost:.3f}  {case.seconds:.1f}s{error}"
    )
