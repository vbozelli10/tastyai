"""Conversation agents: setup, records and model setup (tasks 1.x, 2.x, 3.x)."""

import logging
import subprocess
import sys

import pytest
from pydantic import ValidationError

from tastyai.agents import llm
from tastyai.agents.llm import CallCounter, ConfigError, ModelCallError, call_model, record_tool
from tastyai.agents.records import (
    LoosenedLimit,
    Preferences,
    RecommendedRecipe,
    SearchBrief,
    SearchResult,
    Understanding,
    build_brief,
    new_state,
)
from tastyai.data import settings as S
from tests.conftest import MCP_ROWS, PROJECT_ROOT, live_skip_reason
from tests.scripted import call, run, scripted, text

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS

# ---------------------------------------------------------------- 1.2, 1.4, 1.5, 1.6 setup


def test_package_modules_import():
    import tastyai.agents.checks
    import tastyai.agents.cli
    import tastyai.agents.llm
    import tastyai.agents.orchestrator
    import tastyai.agents.prompts
    import tastyai.agents.records
    import tastyai.agents.render
    import tastyai.agents.search_agent
    import tastyai.agents.tools  # noqa: F401


def test_env_example_names_the_variables_without_a_key():
    lines = (PROJECT_ROOT / ".env.example").read_text().splitlines()
    assert f"{S.API_KEY_VAR}=" in lines  # present, with no value
    assert any(line.startswith(f"{S.ORCHESTRATOR_MODEL_VAR}=") for line in lines)
    assert any(line.startswith(f"{S.SEARCH_MODEL_VAR}=") for line in lines)


def test_env_file_is_ignored_by_git():
    ignored = subprocess.run(["git", "check-ignore", ".env"], cwd=PROJECT_ROOT, capture_output=True, text=True)
    assert ignored.returncode == 0
    example = subprocess.run(
        ["git", "check-ignore", ".env.example"], cwd=PROJECT_ROOT, capture_output=True, text=True
    )
    assert example.returncode != 0  # the example is committed


def test_live_tests_are_skipped_without_a_key():
    assert "OPENROUTER_API_KEY" in live_skip_reason(True, None)
    assert "OPENROUTER_API_KEY" in live_skip_reason(True, "  ")
    assert "--live" in live_skip_reason(False, "a-key")
    assert live_skip_reason(True, "a-key") is None


def test_live_test_file_is_skipped_without_a_key(tmp_path):
    """Run the live tests for real, from a folder with no .env and no key: every one is skipped."""
    import os

    env = {k: v for k, v in os.environ.items() if k != S.API_KEY_VAR}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", str(PROJECT_ROOT / "tests" / "test_agents_live.py"), "--live", "-q",
         "-rs", "-p", "no:cacheprovider", "--rootdir", str(PROJECT_ROOT), "-c", str(PROJECT_ROOT / "pyproject.toml")],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "skipped" in done.stdout and "passed" not in done.stdout and "failed" not in done.stdout
    assert "OPENROUTER_API_KEY is not set" in done.stdout


def test_chat_command_prints_its_usage():
    done = subprocess.run(
        [sys.executable, "-m", "tastyai.agents.cli", "--help"], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0
    assert "tastyai-chat" in done.stdout and "--data-dir" in done.stdout


# ---------------------------------------------------------------- 2.1, 2.2 records


def test_preferences_reject_a_limit_of_zero():
    for field in ("max_total_minutes", "max_carbs_g", "max_kcal"):
        with pytest.raises(ValidationError):
            Preferences(**{field: 0})
        with pytest.raises(ValidationError):
            Preferences(**{field: -5})
    assert Preferences(max_total_minutes=30, max_carbs_g=20.5).max_total_minutes == 30


def test_preferences_tidy_the_ingredients_to_avoid():
    assert Preferences(avoid_ingredients=[" Mushrooms ", "mushrooms", "", "Bell  Pepper"]).avoid_ingredients == [
        "mushrooms",
        "bell pepper",
    ]


def test_brief_wants_three_recipes_unless_told():
    assert SearchBrief(description="dinner").wanted == S.DEFAULT_RECIPES_WANTED == 3
    assert SearchBrief(description="dinner", wanted=5).wanted == 5
    for wanted in (0, 6):
        with pytest.raises(ValidationError):
            SearchBrief(description="dinner", wanted=wanted)
    with pytest.raises(ValidationError):
        SearchBrief(description="")


def test_result_and_understanding_records_build():
    recipe = RecommendedRecipe.model_validate({**QUICK, "reason": "Quick and low-carb."})
    result = SearchResult(
        outcome="found_loosened",
        recipes=[recipe],
        loosened=[LoosenedLimit(limit="max_total_minutes", asked=10, used=20)],
    )
    assert result.recipes[0].total_minutes == 20 and result.loosened[0].used == 20
    with pytest.raises(ValidationError):
        SearchResult(outcome="maybe")
    understanding = Understanding.model_validate(
        {"action": "search", "preferences": {"description": "italian dinner", "low_carb": True}}
    )
    assert understanding.preferences.low_carb and understanding.reply == ""


# ---------------------------------------------------------------- 2.3 New session


def test_new_session_is_empty():
    state = new_state()
    assert state["messages"] == [] and state["shown"] == [] and state["chosen_id"] is None
    assert Preferences.model_validate(state["preferences"]) == Preferences()


# ---------------------------------------------------------------- 2.4 Brief carries the state


def test_brief_carries_the_state():
    preferences = Preferences(description="italian dinner", low_carb=True, max_total_minutes=30)
    brief = build_brief(preferences, [QUICK, SLOW])
    assert brief.low_carb is True and brief.max_total_minutes == 30
    assert brief.exclude_ids == [QUICK["id"], SLOW["id"]]
    assert brief.description == "italian dinner"
    assert not hasattr(brief, "messages")  # a brief has no place for the conversation


def test_brief_carries_every_preference():
    preferences = Preferences(
        description="lunch", max_carbs_g=15, max_kcal=400, vegetarian=True, dairy_free=True,
        avoid_ingredients=["mushrooms"],
    )
    brief = build_brief(preferences, [])
    for field in Preferences.model_fields:
        assert getattr(brief, field) == getattr(preferences, field), field


# ---------------------------------------------------------------- 3.1 models from the environment


def test_model_names_come_from_the_environment(monkeypatch):
    monkeypatch.delenv(S.ORCHESTRATOR_MODEL_VAR, raising=False)
    monkeypatch.delenv(S.SEARCH_MODEL_VAR, raising=False)
    assert llm.model_names() == (S.DEFAULT_ORCHESTRATOR_MODEL, S.DEFAULT_SEARCH_MODEL)
    monkeypatch.setenv(S.ORCHESTRATOR_MODEL_VAR, "vendor/model-a")
    monkeypatch.setenv(S.SEARCH_MODEL_VAR, "vendor/model-b")
    assert llm.model_names() == ("vendor/model-a", "vendor/model-b")


def test_models_are_created_with_the_settings(monkeypatch):
    monkeypatch.setenv(S.API_KEY_VAR, "not-a-real-key")
    monkeypatch.setenv(S.ORCHESTRATOR_MODEL_VAR, "vendor/model-a")
    monkeypatch.setenv(S.SEARCH_MODEL_VAR, "vendor/model-b")
    models = llm.make_models()
    assert models.orchestrator.model_name == "vendor/model-a" and models.search.model_name == "vendor/model-b"
    for model, limit in (
        (models.orchestrator, S.ORCHESTRATOR_MAX_OUTPUT_TOKENS),
        (models.search, S.SEARCH_AGENT_MAX_OUTPUT_TOKENS),
    ):
        assert model.temperature == 0 and model.max_tokens == limit
        assert model.extra_body == {"reasoning": {"enabled": False}}  # hidden reasoning is off
        assert model.openai_api_base == S.OPENROUTER_BASE_URL


# ---------------------------------------------------------------- 3.2 API key missing


def test_api_key_missing_names_the_variable(monkeypatch):
    monkeypatch.delenv(S.API_KEY_VAR, raising=False)
    with pytest.raises(ConfigError, match=S.API_KEY_VAR):
        llm.make_models()


def test_api_key_missing_stops_the_command(tmp_path):
    import os

    env = {k: v for k, v in os.environ.items() if k != S.API_KEY_VAR}
    done = subprocess.run(
        [sys.executable, "-m", "tastyai.agents.cli"], cwd=tmp_path, env=env, capture_output=True, text=True,
        timeout=60, input="hello\n",
    )
    assert done.returncode == 2
    assert S.API_KEY_VAR in done.stderr
    assert "tastyai>" not in done.stdout  # nothing was answered: no model call was made


# ---------------------------------------------------------------- 3.3 tokens are logged


def test_every_model_call_logs_its_tokens(caplog):
    model = scripted(call("search_recipes", query="dinner"))
    with caplog.at_level(logging.INFO, logger="tastyai.agents"):
        run(call_model(model, [], label="search-agent"))
    assert "search-agent" in caplog.text and "model=scripted-model" in caplog.text
    assert "input_tokens=120" in caplog.text and "output_tokens=30" in caplog.text


# ---------------------------------------------------------------- 4.1 the scripted model


def test_scripted_model_returns_its_replies_in_order():
    model = scripted(text("first"), text("second"))
    assert run(call_model(model, [], label="t")).content == "first"
    assert run(call_model(model, [], label="t")).content == "second"
    assert len(model.calls) == 2


# ---------------------------------------------------------------- D13 retry and the call counter


def test_a_failed_model_call_is_retried_once():
    model = scripted(RuntimeError("timeout"), text("ok"))
    counter = CallCounter(limit=3)
    assert run(call_model(model, [], label="t", counter=counter)).content == "ok"
    assert counter.used == 2  # the failed attempt counts
    with pytest.raises(ModelCallError):
        run(call_model(scripted(RuntimeError("a"), RuntimeError("b")), [], label="t"))


def test_record_tool_has_no_references():
    tool = record_tool(Understanding, "understand", "d")
    assert "$ref" not in str(tool) and "$defs" not in str(tool)
    assert "max_total_minutes" in tool["function"]["parameters"]["properties"]["preferences"]["properties"]
