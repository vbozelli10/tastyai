"""Setup of the evaluation (add-evaluation-suite, tasks 1.x)."""

from __future__ import annotations

import subprocess
import sys

from tastyai.data import settings as S
from tastyai.data.settings import PROJECT_ROOT, Paths


def test_evaluation_settings():
    assert S.JUDGE_MODEL_VAR == "TASTYAI_JUDGE_MODEL"
    assert S.DEFAULT_JUDGE_MODEL == "openai/gpt-6-luna"
    assert S.JUDGE_TEMPERATURE == 0.0
    assert S.JUDGE_MAX_OUTPUT_TOKENS == 900
    assert S.JUDGE_EARLIER_TURN_CHARS == 1500
    assert S.JUDGE_CRITERIA == ("relevance", "faithfulness", "language", "conversation")
    assert S.EVAL_MAX_COST_USD == 0.75
    assert S.EVAL_CATALOG_MAX_ROWS == 600
    assert S.EVAL_IDS_PER_SEARCH == 25
    assert S.EVAL_CATALOG_SEED == 42
    assert (S.CALIBRATION_EXAMPLES, S.CALIBRATION_MIN_IN_BAND) == (16, 14)
    assert S.JUDGE_MAX_MISSING_SHARE == 0.1
    assert S.REGRESSION_EXPECT_POINTS == 10.0
    assert S.REGRESSION_JUDGE_DROP == 0.3
    assert S.REGRESSION_COST_RISE == 0.25
    assert S.LANGUAGE_MIN_WORDS == 8
    assert S.EVAL_ENVIRONMENT == "evaluation"
    assert S.EVAL_TRACE_TAG == "eval"
    assert S.EVALS_DIR == PROJECT_ROOT / "evals"
    assert Paths().evals == PROJECT_ROOT / "data" / "evals"


def test_env_example_names_the_judge_without_a_value():
    lines = (PROJECT_ROOT / ".env.example").read_text().splitlines()
    assert f"{S.JUDGE_MODEL_VAR}=" in lines


def test_the_package_imports_without_langfuse_or_yaml():
    code = "import sys, tastyai.evals; print('langfuse' in sys.modules, 'yaml' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.split() == ["False", "False"]


def test_the_command_is_installed():
    out = subprocess.run(
        [sys.executable, "-m", "tastyai.evals.cli", "--help"], capture_output=True, text=True, check=True
    ).stdout
    assert "tastyai-eval" in out
