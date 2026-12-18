"""The `tastyai-eval` command (add-evaluation-suite, design D15)."""

from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tastyai.data import settings as S

EXIT_PASSED = 0
EXIT_REGRESSION = 1
EXIT_NOT_READY = 2  # no model key, an invalid cases file, an unknown case, no evaluation catalog
EXIT_NO_TOOLS = 3  # the recipe tools could not be started
EXIT_CAPPED = 5  # the cost cap stopped the run


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tastyai-eval", description="Evaluate the TastyAI assistant")
    commands = p.add_subparsers(dest="command", required=True)
    build = commands.add_parser(
        "build-catalog", help="build the evaluation catalog from the full catalog and the cases (needs the full index)"
    )
    build.add_argument("--data-dir", type=Path, default=None, help="the data folder of the full catalog (default: ./data)")

    run = commands.add_parser("run", help="hold every case with the assistant, check and judge it, and compare with the baseline")
    run.add_argument("--cases", default="", help="run only these cases: ids separated by commas")
    run.add_argument("--no-judge", action="store_true", help="run the checks only: no call to the judge's model")
    run.add_argument("--max-cost", type=float, default=S.EVAL_MAX_COST_USD, help="stop before the next case once this much was spent, in US dollars (default: %(default)s)")  # noqa: E501
    run.add_argument("--write-baseline", action="store_true", help="replace the baseline with this run, when it ran every case and no rule failed")  # noqa: E501
    run.add_argument("--no-tracing", action="store_true", help="do not send the run to LangFuse")
    run.add_argument("--verbose", action="store_true", help="log what each step does")
    run.add_argument("--data-dir", type=Path, default=None, help=argparse.SUPPRESS)
    run.add_argument("--baseline", type=Path, default=None, help=argparse.SUPPRESS)
    run.add_argument("--cases-file", type=Path, default=None, help=argparse.SUPPRESS)

    calibrate = commands.add_parser("calibrate", help="judge the calibration examples only, and say whether the judge is trusted")
    calibrate.add_argument("--no-tracing", action="store_true", help="do not send the calibration to LangFuse")
    calibrate.add_argument("--verbose", action="store_true", help="log what each step does")
    return p


# ---------------------------------------------------------------------- what a run is made of


@dataclass
class Parts:
    """What the cases run with, apart from the judge and the tracer: the real ones, or stand-ins in the tests."""

    orchestrator: Any
    search: Any
    open_tools: Callable[[], AbstractAsyncContextManager[Any]]
    catalog: dict[str, dict[str, Any]]
    models: dict[str, str]
    translator: Any | None = None
    illustrator: Callable[[Path], Any] | None = None


def real_parts(data_dir: Path, run_dir: Path, write: Callable[[str], None]) -> Parts:
    """The real models and the recipes MCP server on the index of the evaluation catalog.

    Raises CatalogMissing or ConfigError before any call.
    """
    from tastyai.agents.image import Illustrator, image_model_name
    from tastyai.agents.llm import api_key, make_models, model_names, translation_model_name
    from tastyai.agents.tools import open_recipe_tools
    from tastyai.evals import catalog

    catalog.require()
    models = make_models()
    key = api_key()
    root = data_dir / "evals" / "index"
    if not (catalog.index_paths(root=root).data_dir / catalog.READY_MARK).exists():
        write("Building the index of the evaluation catalog (once for each version of it, about a minute)...")
    paths, _ = catalog.ensure_index(root=root)
    run_dir.mkdir(parents=True, exist_ok=True)
    orchestrator_name, search_name = model_names()
    return Parts(
        orchestrator=models.orchestrator,
        search=models.search,
        open_tools=lambda: open_recipe_tools(paths, run_dir / "recipes-server.log"),
        catalog=catalog.load_rows(),
        models={
            "assistant": orchestrator_name,
            "search": search_name,
            "translation": translation_model_name(),
            "image": image_model_name(),
        },
        translator=models.translator,
        illustrator=lambda folder: Illustrator(key, folder),
    )


def real_judge() -> tuple[Any, str]:
    from tastyai.evals.judge import judge_model_name, make_judge_model

    name = judge_model_name()
    return make_judge_model(name), name


def git_version() -> tuple[str, bool | None]:
    """The short sha of the code and whether the tree has no change; ("unknown", None) outside git."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=S.PROJECT_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        changes = subprocess.run(
            ["git", "status", "--porcelain"], cwd=S.PROJECT_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        return sha, not changes
    except (OSError, subprocess.CalledProcessError):
        return "unknown", None


def calibration_line(calibration: Any, judge_name: str) -> str:
    trust = "trusted" if calibration.trusted else "not trusted: its scores will not decide a regression"
    return (
        f"Judge {judge_name}: {calibration.in_band} of {len(calibration.results)} calibration examples "
        f"in their band (needs {calibration.needed}): {trust}"
    )


def _err(message: str) -> None:
    print(message, file=sys.stderr)


def _logging(verbose: bool) -> None:
    import logging

    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")


def _tracer(no_tracing: bool):
    from tastyai.agents import tracing

    tracer = tracing.from_environment(switched_off=no_tracing, environment=S.EVAL_ENVIRONMENT)
    tracer.check()
    return tracer


def _tracing_line(tracer: Any) -> str:
    from tastyai.agents import tracing

    if tracer.on:
        return "traced in LangFuse, environment evaluation"
    return f"not traced: {tracing.describe_reason(tracer.reason)}"


# ---------------------------------------------------------------------- run


def run(
    args: argparse.Namespace,
    *,
    parts: Callable[[Path, Path, Callable[[str], None]], Parts] = real_parts,
    judge: Callable[[], tuple[Any, str]] = real_judge,
    write: Callable[[str], None] = print,
) -> int:
    from tastyai.agents.llm import ConfigError, api_key, load_env
    from tastyai.agents.tools import ToolsUnavailable
    from tastyai.data.settings import Paths
    from tastyai.evals import report
    from tastyai.evals.cases import CasesError, load_cases, select
    from tastyai.evals.catalog import CatalogMissing
    from tastyai.evals.judge import load_calibration, same_family
    from tastyai.evals.runner import Setup, run_cases

    _logging(args.verbose)
    load_env()
    try:
        every = load_cases(args.cases_file) if args.cases_file else load_cases()
        ids = [i.strip() for i in args.cases.split(",") if i.strip()]
        chosen = select(every, ids) if ids else every
        api_key()
    except (CasesError, ConfigError) as e:
        _err(str(e))
        return EXIT_NOT_READY
    data_dir = args.data_dir or Paths().data_dir
    sha, clean = git_version()
    run_id = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{sha}"
    run_dir = data_dir / "evals" / "runs" / run_id
    try:
        made = parts(data_dir, run_dir, write)
        judge_model, judge_name = judge() if not args.no_judge else (None, "")
    except (CatalogMissing, ConfigError) as e:
        _err(str(e))
        return EXIT_NOT_READY
    tracer = _tracer(args.no_tracing)
    warnings = []
    if judge_model is not None and same_family(judge_name, made.models.get("assistant", "")):
        warnings.append(
            f"the judge ({judge_name}) is of the same family as the assistant ({made.models['assistant']}): "
            "it may favour its replies. Set TASTYAI_JUDGE_MODEL to a model of another family."
        )
    write(f"Run {run_id}: {len(chosen)} case{'s' if len(chosen) != 1 else ''}, {_tracing_line(tracer)}")
    for warning in warnings:
        write(f"Warning: {warning}")
    setup = Setup(
        orchestrator=made.orchestrator,
        search=made.search,
        open_tools=made.open_tools,
        catalog=made.catalog,
        tracer=tracer,
        translator=made.translator,
        judge=judge_model,
        illustrator=made.illustrator,
    )
    try:
        result = asyncio.run(
            run_cases(
                chosen,
                setup,
                run_id=run_id,
                run_dir=run_dir,
                max_cost=args.max_cost,
                examples=load_calibration() if judge_model is not None else None,
                on_case=lambda case: write(report.case_line(case)),
                on_calibration=lambda c: write(calibration_line(c, judge_name)),
            )
        )
    except ToolsUnavailable as e:
        _err(str(e))
        return EXIT_NO_TOOLS
    finally:
        tracer.send()

    scores = {c.id: report.case_scores(c) for c in result.cases}
    baseline_path = args.baseline or report.BASELINE_FILE
    baseline = report.load_baseline(baseline_path)
    comparison = report.compare(
        scores, baseline, judge_usable=report.judge_usable(result, scores), complete=not result.capped
    )
    models = dict(made.models)
    if judge_model is not None:
        models["judge"] = judge_name
    meta = {
        "git_sha": sha,
        "git_clean": clean,
        "models": models,
        "cases_asked": [c.id for c in chosen],
        "traced": tracer.on,
        "warnings": warnings,
    }
    _, md_path = report.write(result, comparison, meta, run_dir)
    for line in summary(result, comparison, scores):
        write(line)
    write(f"Report: {md_path}")
    if args.write_baseline:
        written, why = report.write_baseline(result, scores, [c.id for c in every], meta, baseline_path)
        write(f"Baseline: {why}" if written else f"The baseline was left as it is: {why}.")
    if result.capped:
        return EXIT_CAPPED
    return EXIT_REGRESSION if comparison.regression else EXIT_PASSED


def summary(result: Any, comparison: Any, scores: dict[str, dict[str, Any]]) -> list[str]:
    from tastyai.evals import report

    totals = report.totals(result, scores)
    if result.capped:
        verdict = f"incomplete: the cost cap of ${result.max_cost:.2f} stopped the run; not run: {', '.join(result.not_run)}"
    else:
        verdict = "a regression" if comparison.regression else "not a regression"
    lines = ["", f"Verdict: {verdict}"]
    lines += [f"  worse: {w}" for w in comparison.worse]
    if comparison.note:
        lines.append(f"  ({comparison.note})")
    rules, expect = totals["rules"], totals["expect"]
    rate = "" if expect["rate"] is None else f" ({expect['rate']:.1f}%)"
    lines.append(
        f"Cases passed {totals['cases_passed']}/{totals['cases']}, rules {rules['passed']}/{rules['total']}, "
        f"expected behaviour {expect['passed']}/{expect['total']}{rate}"
    )
    means = [f"{c} {m:.2f}" for c, m in totals["means"].items() if m is not None]
    if means:
        lines.append("Judge: " + ", ".join(means))
    if comparison.flips:
        lines.append(f"Flips: {len(comparison.flips)}, listed in the report")
    if comparison.new:
        lines.append(f"New cases, not compared: {', '.join(comparison.new)}")
    cost = totals["cost"]
    lower = "" if cost["complete"] else " at least"
    lines.append(
        f"Cost{lower} ${cost['total']:.4f}: assistant ${cost['assistant']:.4f}, judge ${cost['judge']:.4f}, "
        f"images ${cost['images']:.4f}, calibration ${cost['calibration']:.4f}; {totals['seconds']} s"
    )
    return lines


# ---------------------------------------------------------------------- calibrate


def calibrate(
    args: argparse.Namespace, *, judge: Callable[[], tuple[Any, str]] = real_judge, write: Callable[[str], None] = print
) -> int:
    from tastyai.agents.llm import ConfigError, api_key, load_env
    from tastyai.agents.tracing import TraceLabels
    from tastyai.evals import judge as J

    _logging(args.verbose)
    load_env()
    try:
        api_key()
        judge_model, judge_name = judge()
    except ConfigError as e:
        _err(str(e))
        return EXIT_NOT_READY
    tracer = _tracer(args.no_tracing)
    examples = J.load_calibration()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    async def go():
        with tracer.with_tags(S.EVAL_TRACE_TAG).turn("calibration", TraceLabels(session_id=f"eval-calibration-{stamp}")) as root:
            result = await J.calibrate(judge_model, examples)
            root.put(output={"in_band": result.in_band, "examples": len(examples)})
        return result, root

    try:
        result, root = asyncio.run(go())
    finally:
        tracer.send()
    write(calibration_line(result, judge_name))
    for r in result.results:
        if not r.in_band:
            score = "missing" if r.score is None else r.score
            write(f"  out of band: {r.example} ({r.criterion}, band {r.band[0]}-{r.band[1]}): {score}. {r.reason}")
    usage = root.usage()
    write(f"Cost{'' if usage.cost_complete else ' at least'} ${usage.cost_usd:.4f}")
    return EXIT_PASSED if result.trusted else EXIT_REGRESSION


def build_catalog(args: argparse.Namespace) -> int:
    from tastyai.data.search import RecipeSearch
    from tastyai.data.settings import Paths
    from tastyai.evals import catalog
    from tastyai.evals.cases import CasesError, load_cases

    try:
        cases = load_cases()
    except CasesError as e:
        print(e, file=sys.stderr)
        return EXIT_NOT_READY
    paths = Paths(args.data_dir) if args.data_dir else Paths()
    if not paths.catalog.exists() or not paths.qdrant.exists():
        print("The full catalog and its index are needed: run `tastyai-data run all`.", file=sys.stderr)
        return EXIT_NOT_READY
    search = RecipeSearch(paths)
    try:
        built = catalog.build(cases, search, paths.catalog)
    finally:
        search.close()
    print(
        f"Wrote {built.path} with {built.rows} recipes: {built.wanted} for the cases and "
        f"{built.distractors} distractors."
    )
    return EXIT_PASSED


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    if args.command == "build-catalog":
        sys.exit(build_catalog(args))
    if args.command == "run":
        sys.exit(run(args))
    if args.command == "calibrate":
        sys.exit(calibrate(args))


if __name__ == "__main__":
    main()
