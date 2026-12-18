"""The `tastyai-eval run` and `calibrate` commands with stand-ins (add-evaluation-suite, tasks 8.2 and 9.x; D12, D15).

Each test runs in an empty folder, so the project's `.env` is never read: the keys are
the test's own, and nothing is sent anywhere unless the test starts the stand-in service.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest
import yaml

from tastyai.data import settings as S
from tastyai.evals import cli
from tastyai.evals.catalog import CatalogMissing
from tests.evals_stand_ins import (
    Opener,
    hello_case,
    hello_reply,
    judge_answer,
    search_case,
    search_replies,
    searcher,
)
from tests.scripted import scripted
from tests.traced import ROWS, costing
from tests.tracing_service import TracingService

ASSISTANT = "anthropic/claude-haiku-5.5"
KEY = "sk-or-test-key-never-shown-7f3a"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An empty working folder with a model key, no tracing keys, and the cases file of the test."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(S.API_KEY_VAR, KEY)
    for name in (S.TRACE_PUBLIC_KEY_VAR, S.TRACE_SECRET_KEY_VAR, S.TRACE_BASE_URL_VAR, "TASTYAI_JUDGE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "cases.yaml").write_text(yaml.safe_dump([search_case(), hello_case("hi")]))
    return tmp_path


class Stand:
    """Stand-in parts and judge for the command; records whether they were asked for."""

    def __init__(self, cost: float | None = 0.001, judge_score: int = 4, opener=None, missing_catalog=False,
                 judge_name="openai/gpt-6-luna"):  # fmt: skip
        self.cost, self.judge_score, self.opener = cost, judge_score, opener or Opener()
        self.missing_catalog, self.judge_name = missing_catalog, judge_name
        self.asked = []
        self.judge_model = None

    def parts(self, data_dir: Path, run_dir: Path, write):
        self.asked.append("parts")
        if self.missing_catalog:
            raise CatalogMissing("The evaluation catalog is missing: evals/catalog.parquet.")
        return cli.Parts(
            orchestrator=scripted(*search_replies(cost=self.cost), costing(hello_reply(), self.cost)),
            search=searcher(),
            open_tools=self.opener,
            catalog=dict(ROWS),
            models={"assistant": ASSISTANT, "search": ASSISTANT},
        )

    def judge(self):
        self.asked.append("judge")
        self.judge_model = scripted(*[lambda m, f=judge_answer(self.judge_score): costing(f(m), 0.0001) for _ in range(40)])
        return self.judge_model, self.judge_name


def args(folder: Path, *extra: str):
    return cli.parser().parse_args(
        ["run", "--cases-file", str(folder / "cases.yaml"), "--data-dir", str(folder / "data"),
         "--baseline", str(folder / "baseline.json"), *extra]
    )  # fmt: skip


def run(folder, stand, *extra):
    lines: list[str] = []
    status = cli.run(args(folder, *extra), parts=stand.parts, judge=stand.judge, write=lines.append)
    return status, lines


def report_of(lines) -> dict:
    path = Path(next(line for line in lines if line.startswith("Report: "))[len("Report: ") :])
    return json.loads(path.with_suffix(".json").read_text())


# ---------------------------------------------------------------- run (9.1)


def test_a_run_that_passes(folder):
    """Scenario: A run that passes - a line per case and a summary, exit 0."""
    status, lines = run(folder, Stand())
    assert status == cli.EXIT_PASSED
    assert lines[0].startswith("Run ") and lines[0].endswith(": 2 cases, not traced: no LangFuse keys are set")
    assert any(line.startswith("Judge openai/gpt-6-luna: 8 of 16 calibration examples") for line in lines)
    assert any(line.startswith("✓ italian  2 turns") for line in lines)
    assert any(line.startswith("✓ hi  1 turns") for line in lines)
    assert "Verdict: not a regression" in lines
    data = report_of(lines)
    assert data["verdict"] == "passed" and data["run"]["models"]["judge"] == "openai/gpt-6-luna"
    assert data["run"]["cases_run"] == ["italian", "hi"] and not data["run"]["judge_trusted"]


def test_a_regression(folder):
    """Scenario: A regression - the summary names what is worse, exit 1."""
    status, lines = run(folder, Stand(cost=0.001), "--write-baseline")
    assert status == cli.EXIT_PASSED and any(line.startswith("Baseline: wrote ") for line in lines)
    status, lines = run(folder, Stand(cost=0.01))
    assert status == cli.EXIT_REGRESSION
    assert "Verdict: a regression" in lines
    assert any(line.startswith("  worse: cost: $") and "higher" in line for line in lines)


def test_the_baseline_is_not_written_after_some_cases(folder):
    (folder / "baseline.json").write_text('{"cases": {}}')
    status, lines = run(folder, Stand(), "--cases", "hi", "--write-baseline")
    assert status == cli.EXIT_PASSED
    assert "The baseline was left as it is: the run did not hold every case (1 of 2 ran)." in lines
    assert (folder / "baseline.json").read_text() == '{"cases": {}}'


def test_the_cost_cap_ends_with_its_own_status(folder):
    status, lines = run(folder, Stand(cost=0.2), "--no-judge", "--max-cost", "0.1")
    assert status == cli.EXIT_CAPPED
    assert any(line.startswith("Verdict: incomplete: the cost cap of $0.10 stopped the run; not run: hi") for line in lines)


def test_another_family_is_said(folder):
    """Scenario: Another family - the report says the judge is of the assistant's family."""
    status, lines = run(folder, Stand(judge_name="anthropic/claude-sonnet-5.5"))
    assert any(line.startswith("Warning: the judge (anthropic/claude-sonnet-5.5) is of the same family") for line in lines)
    assert "same family" in report_of(lines)["run"]["warnings"][0]


def test_without_the_judge_no_judge_is_made(folder):
    stand = Stand()
    status, lines = run(folder, stand, "--no-judge")
    assert status == cli.EXIT_PASSED and "judge" not in stand.asked
    assert all(t["judgements"] == {} for c in report_of(lines)["cases"] for t in c["turns"])


# ---------------------------------------------------------------- before any call (9.2)


def test_no_model_key(folder, monkeypatch, capsys):
    """Scenario: No model key - exit 2, the variable named, before any call."""
    monkeypatch.delenv(S.API_KEY_VAR)
    stand = Stand()
    assert run(folder, stand)[0] == cli.EXIT_NOT_READY
    assert S.API_KEY_VAR in capsys.readouterr().err and stand.asked == []


def test_an_unknown_case(folder, capsys):
    stand = Stand()
    assert run(folder, stand, "--cases", "hi,nope")[0] == cli.EXIT_NOT_READY
    assert "no case has the id nope" in capsys.readouterr().err and stand.asked == []


def test_no_evaluation_catalog(folder, capsys):
    assert run(folder, Stand(missing_catalog=True))[0] == cli.EXIT_NOT_READY
    assert "The evaluation catalog is missing" in capsys.readouterr().err


def test_the_recipe_tools_cannot_start(folder, capsys):
    status, _ = run(folder, Stand(opener=Opener(fail_to_start=True)), "--no-judge")
    assert status == cli.EXIT_NO_TOOLS and "could not be started" in capsys.readouterr().err


# ---------------------------------------------------------------- calibrate (9.3)


def test_calibrating_alone(folder):
    """Scenario: Calibrating alone - the examples only, how many in their band, no conversation."""
    stand = Stand()
    lines: list[str] = []
    status = cli.calibrate(cli.parser().parse_args(["calibrate"]), judge=stand.judge, write=lines.append)
    assert stand.asked == ["judge"] and len(stand.judge_model.calls) == 16
    assert lines[0] == (
        "Judge openai/gpt-6-luna: 8 of 16 calibration examples in their band (needs 14): "
        "not trusted: its scores will not decide a regression"
    )
    assert sum(line.startswith("  out of band: ") for line in lines) == 8
    assert lines[-1] == "Cost $0.0016"
    assert status == cli.EXIT_REGRESSION


# ---------------------------------------------------------------- end to end (9.4, 8.2)


def test_a_run_with_stand_ins(folder, monkeypatch):
    """Scenario: A run with stand-ins - a report and a verdict, without any network request."""

    def no_network(*args, **kwargs):
        raise AssertionError("a connection was attempted")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    status, lines = run(folder, Stand())
    assert status == cli.EXIT_PASSED
    data = report_of(lines)
    assert [c["id"] for c in data["cases"]] == ["italian", "hi"] and data["verdict"] == "passed"
    assert data["comparison"]["note"] == "no baseline: only the rules counted"
    run_dir = next((folder / "data" / "evals" / "runs").iterdir())
    assert {p.name for p in run_dir.iterdir()} >= {"report.json", "report.md", "memory"}


def test_no_key_in_the_report(folder, monkeypatch, capsys):
    """Scenario: No key in the report - with every key set, neither the report nor the output holds one."""
    service = TracingService()
    try:
        monkeypatch.setenv(S.TRACE_PUBLIC_KEY_VAR, service.public_key)
        monkeypatch.setenv(S.TRACE_SECRET_KEY_VAR, service.secret_key)
        monkeypatch.setenv(S.TRACE_BASE_URL_VAR, service.base_url)
        status, lines = run(folder, Stand(), "--write-baseline")
    finally:
        service.close()
    assert status == cli.EXIT_PASSED
    assert lines[0].endswith("traced in LangFuse, environment evaluation")
    assert service.scores and {s["environment"] for s in service.scores} == {"evaluation"}
    written = "\n".join(lines) + capsys.readouterr().err
    for path in [*(folder / "data" / "evals" / "runs").rglob("report.*"), folder / "baseline.json"]:
        written += path.read_text()
    for key in (KEY, service.public_key, service.secret_key):
        assert key not in written
