"""The two GitHub workflows, read as files (add-evaluation-suite, tasks 10.1 to 10.3; design D16)."""

from __future__ import annotations

import re

import pytest
import yaml

from tastyai.data import settings as S

WORKFLOWS = S.PROJECT_ROOT / ".github" / "workflows"


def load(name: str) -> tuple[dict, str]:
    text = (WORKFLOWS / name).read_text()
    data = yaml.safe_load(text)
    data["on"] = data.pop(True, data.get("on"))  # YAML 1.1 reads the key `on` as true
    return data, text


@pytest.fixture(scope="module")
def tests():
    return load("tests.yml")


@pytest.fixture(scope="module")
def evaluation():
    return load("evaluation.yml")


def steps(data: dict) -> list[dict]:
    [job] = data["jobs"].values()
    return job["steps"]


def runs(data: dict) -> str:
    return "\n".join(step.get("run", "") for step in steps(data))


# ---------------------------------------------------------------- the free tests (10.1)


def test_a_push(tests):
    """Scenario: A push - the free tests run on every push, and fail when a test fails."""
    data, _ = tests
    assert set(data["on"]) == {"push", "pull_request"} and data["on"]["push"] is None  # every branch
    assert re.search(r"^pytest -q$", runs(data), re.M)
    assert "--live" not in runs(data) and "tastyai-eval" not in runs(data)


def test_a_pull_request_from_elsewhere(tests):
    """Scenario: A pull request from elsewhere - no secret is used, and the token can only read."""
    data, text = tests
    assert "secrets." not in text and "pull_request_target" not in text
    assert data["permissions"] == {"contents": "read"}


def test_the_free_tests_install_the_cpu_build_and_cache_the_model(tests):
    data, _ = tests
    commands = runs(data)
    assert commands.index("download.pytorch.org/whl/cpu") < commands.index('pip install -e ".[dev]"')
    caches = [s for s in steps(data) if s.get("uses", "").startswith("actions/cache@")]
    assert caches and "huggingface" in caches[0]["with"]["path"] and "bge-m3" in caches[0]["with"]["key"]
    python = next(s for s in steps(data) if s.get("uses", "").startswith("actions/setup-python@"))
    assert python["with"] == {"python-version": "3.12", "cache": "pip"}


# ---------------------------------------------------------------- the evaluation (10.2)


def test_never_on_its_own(evaluation):
    """Scenario: Never on its own - only a person starts it."""
    data, _ = evaluation
    assert list(data["on"]) == ["workflow_dispatch"]
    inputs = data["on"]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"cases", "judge", "max_cost"}
    assert inputs["cases"]["default"] == "" and inputs["judge"]["default"] is True
    assert float(inputs["max_cost"]["default"]) == S.EVAL_MAX_COST_USD


def test_started_twice(evaluation):
    """Scenario: Started twice - the second run waits for the first."""
    data, _ = evaluation
    assert data["concurrency"] == {"group": "evaluation", "cancel-in-progress": False}


def test_a_missing_secret(evaluation):
    """Scenario: A missing secret - the first step fails and names the secret, before anything is installed."""
    data, text = evaluation
    first = steps(data)[0]
    assert "OPENROUTER_API_KEY" in first["run"] and "exit 1" in first["run"]
    assert set(re.findall(r"secrets\.(\w+)", text)) == {
        "OPENROUTER_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL",
    }  # fmt: skip


def test_the_run_its_report_and_its_status(evaluation):
    """Scenario: A regression in continuous integration - the page shows the summary, and the workflow fails."""
    data, text = evaluation
    [job] = data["jobs"].values()
    assert job["timeout-minutes"] == 30 and data["permissions"] == {"contents": "read"}
    run = next(s for s in steps(data) if s.get("id") == "evaluation")
    assert "tastyai-eval run" in run["run"] and "--no-judge" in run["run"] and "--cases" in run["run"]
    assert "${{ inputs." not in run["run"]  # the inputs reach the script through the environment only
    summary = next(s for s in steps(data) if "GITHUB_STEP_SUMMARY" in s.get("run", ""))
    artifact = next(s for s in steps(data) if s.get("uses", "").startswith("actions/upload-artifact@"))
    last = steps(data)[-1]
    assert summary["if"] == artifact["if"] == last["if"] == "always()"
    assert artifact["with"]["retention-days"] == 30 and artifact["with"]["path"] == "data/evals/runs/"
    assert "0) " in last["run"] and "exit 1" in last["run"]
