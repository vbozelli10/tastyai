"""A live evaluation of one case: the real models, the real judge and the real LangFuse (add-evaluation-suite, task 11.1).

Spends about two cents and sends traces. Runs only with `pytest --live -m live`, the
OpenRouter key, both LangFuse keys and the evaluation catalog; otherwise it is skipped.
The baseline of the repository is not touched. No key is ever printed.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from tastyai.agents.tracing import LangfuseSink, from_environment
from tastyai.data import settings as S
from tastyai.evals import cli
from tastyai.evals.catalog import CATALOG_FILE

pytestmark = pytest.mark.live

CASE = "vegetarian-en"
READ_BACK_WAIT_S = 90


@pytest.fixture
def ready():
    if not (os.environ.get(S.TRACE_PUBLIC_KEY_VAR, "").strip() and os.environ.get(S.TRACE_SECRET_KEY_VAR, "").strip()):
        pytest.skip(f"live evaluation test: {S.TRACE_PUBLIC_KEY_VAR} and {S.TRACE_SECRET_KEY_VAR} are not both set")
    if not CATALOG_FILE.exists():
        pytest.skip("live evaluation test: the evaluation catalog is missing")


def field(item, name):
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def read_scores(client, **where) -> list:
    # `details` adds the comment, which the read API leaves out by default
    return list(client.api.scores.get_many(limit=100, environment=S.EVAL_ENVIRONMENT, fields="details", **where).data)


def test_one_case_scored_in_langfuse(ready, tmp_path):
    """One case with the judge and tracing on: its scores read back with their names and comments."""
    lines: list[str] = []
    args = cli.parser().parse_args(["run", "--cases", CASE, "--baseline", str(tmp_path / "baseline.json")])
    status = cli.run(args, write=lines.append)
    print("\n".join(lines))
    assert status == cli.EXIT_PASSED, lines
    assert next(line for line in lines if line.startswith("Run ")).endswith("traced in LangFuse, environment evaluation")
    report_md = Path(next(line for line in lines if line.startswith("Report: "))[len("Report: ") :])
    report = json.loads(report_md.with_suffix(".json").read_text())
    [case] = report["cases"]
    assert case["passed"] and report["run"]["judged"]
    turn = case["turns"][0]
    assert turn["trace_id"] and turn["judgements"]["relevance"] != "missing"

    tracer = from_environment(environment=S.EVAL_ENVIRONMENT)
    assert isinstance(tracer.sink, LangfuseSink)
    client = tracer.sink.client
    wanted = {"check.rule.from_catalog", "check.rule.diet", "judge.relevance", "judge.faithfulness"}
    deadline = time.monotonic() + READ_BACK_WAIT_S
    found: list = []
    while time.monotonic() < deadline:
        found = read_scores(client, trace_id=turn["trace_id"])
        if wanted <= {field(s, "name") for s in found}:
            break
        time.sleep(3)
    by_name = {field(s, "name"): s for s in found}
    assert wanted <= set(by_name), f"read back: {sorted(by_name)}"
    relevance = by_name["judge.relevance"]
    assert field(relevance, "value") == turn["judgements"]["relevance"]["score"]
    assert field(relevance, "comment") == turn["judgements"]["relevance"]["reason"]
    assert field(by_name["check.rule.diet"], "value") == 1.0

    session = []
    while time.monotonic() < deadline + 30 and {"case.passed", "case.cost_usd"} - {field(s, "name") for s in session}:
        session = read_scores(client, session_id=case["sessions"][0])
        time.sleep(3)
    assert {"case.passed", "case.cost_usd"} <= {field(s, "name") for s in session}
    tracer.sink.client.shutdown()
