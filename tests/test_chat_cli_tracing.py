"""The terminal command and tracing: the line about tracing, `--no-tracing`, `--metrics`, sending at the end (add-tracing D14).

The recipe tools are a stand-in, so these tests start no server; the tracing service
is a stand-in on this machine. The tests of the command with the real server are in
test_chat_cli.py.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import pytest

from tastyai.agents import cli, render, tracing
from tastyai.agents.llm import Models
from tastyai.agents.tracing import Tracer, Usage
from tastyai.data import settings as S
from tests.conftest import QUICK_ID, TIE_ID
from tests.scripted import call, reply_text, scripted, submit, understand
from tests.test_chat_cli import Terminal
from tests.traced import KeepingSink, costing, stand_in_tools
from tests.tracing_service import TracingService

ITALIAN = {"description": "low-carb Italian dinner", "low_carb": True}


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """A data folder with an index folder, and stand-in recipe tools in place of the server."""
    (tmp_path / "index" / "qdrant").mkdir(parents=True)
    opened = []

    @asynccontextmanager
    async def stand_in(paths, log_file=None):
        tools, _ = stand_in_tools()
        opened.append(tools)
        yield tools

    monkeypatch.setattr(cli, "open_recipe_tools", stand_in)
    return tmp_path


@pytest.fixture
def no_keys(monkeypatch):
    for name in (S.TRACE_PUBLIC_KEY_VAR, S.TRACE_SECRET_KEY_VAR, S.TRACE_BASE_URL_VAR, S.TRACE_CONTENT_VAR):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def service():
    service = TracingService()
    yield service
    service.close()


def keys_of(service, monkeypatch, *, public=True, secret=True):
    if public:
        monkeypatch.setenv(S.TRACE_PUBLIC_KEY_VAR, service.public_key)
    if secret:
        monkeypatch.setenv(S.TRACE_SECRET_KEY_VAR, service.secret_key)
    monkeypatch.setenv(S.TRACE_BASE_URL_VAR, service.base_url)


def answers(*replies: str) -> Models:
    return Models(orchestrator=scripted(*[understand("answer", reply=r) for r in replies]), search=scripted())


def search_and_answer() -> Models:
    orchestrator = scripted(understand("search", **ITALIAN), reply_text(), understand("answer", reply="Enjoy!"))
    search = scripted(call("search_recipes", query="low carb italian"), submit((QUICK_ID, "fits"), (TIE_ID, "fits")))
    return Models(orchestrator=orchestrator, search=search)


def run_command(data_dir, models, *typed, options=(), tracer=None, **kwargs):
    terminal = Terminal(*typed, "exit")
    cli.main(
        ["--data-dir", str(data_dir), "--no-memory", *options],
        models=models,
        read=terminal.read,
        write=terminal.write,
        tracer=tracer,
        **kwargs,
    )
    return terminal.printed


def about_tracing(printed) -> list[str]:
    return [line for line in printed if line.startswith(("Tracing this session", "Tracing is off"))]


def usage_lines(printed) -> list[str]:
    return [line for line in printed if line.startswith("[")]


# ---------------------------------------------------------------- 9.1 only when the command makes its models, or is given a tracer


def test_a_test_with_its_own_models_is_never_traced(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)  # real-looking keys in the environment
    printed = run_command(data_dir, answers("Hello!"), "hello")
    assert "\ntastyai> Hello!" in printed
    assert about_tracing(printed) == []
    assert service.checks == 0 and service.batches == 0  # no request made


def test_the_command_traces_from_the_environment_when_it_makes_its_models(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)
    monkeypatch.setenv(S.API_KEY_VAR, "test-key-not-real")
    monkeypatch.setattr(cli, "make_models", lambda: answers("Hello!"))
    monkeypatch.setattr(cli, "make_illustrator", lambda paths, write: None)
    printed = run_command(data_dir, None, "hello")
    assert len(about_tracing(printed)) == 1 and about_tracing(printed)[0].startswith("Tracing this session in LangFuse")
    assert service.checks == 1 and "turn" in service.names()


# ---------------------------------------------------------------- 9.2 the line about tracing


def test_keys_set(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)
    printed = run_command(data_dir, search_and_answer(), "a low-carb Italian dinner", "thanks", tracer=tracing.from_environment())
    [line] = about_tracing(printed)
    assert line.startswith("Tracing this session in LangFuse: session ")
    session_id = line.rsplit(" ", 1)[1]
    greeting = next(i for i, p in enumerate(printed) if render.GREETING in p)
    assert printed.index(cli.STARTING) < printed.index(line) < greeting  # before the greeting
    roots = [s for s in service.spans if s.name == "turn"]
    assert len(roots) == 2  # each turn was sent
    assert service.attribute("session.id") == {session_id}


def test_no_keys(data_dir, no_keys):
    printed = run_command(data_dir, answers("Hello!"), "hello", tracer=tracing.from_environment())
    assert about_tracing(printed) == []
    assert "\ntastyai> Hello!" in printed


def test_keys_that_the_service_refuses(data_dir, monkeypatch):
    service = TracingService(keys="refuse")
    try:
        keys_of(service, monkeypatch)
        printed = run_command(data_dir, answers("Hello!", "Bye!"), "hello", "bye", tracer=tracing.from_environment())
        assert about_tracing(printed) == ["Tracing is off: LangFuse refused the keys"]
        assert "\ntastyai> Hello!" in printed and "\ntastyai> Bye!" in printed
        assert service.batches == 0
    finally:
        service.close()


def test_only_one_key(data_dir, service, monkeypatch, no_keys):
    keys_of(service, monkeypatch, secret=False)
    printed = run_command(data_dir, answers("Hello!"), "hello", tracer=tracing.from_environment())
    assert about_tracing(printed) == [f"Tracing is off: {S.TRACE_SECRET_KEY_VAR} is not set"]
    assert service.checks == 0


def test_the_keys_are_checked_while_the_tools_start(data_dir, monkeypatch):
    started = []
    service = TracingService(keys="slow", delay_s=0.5)
    try:

        @asynccontextmanager
        async def slow_tools(paths, log_file=None):
            import asyncio

            started.append(service.checks)
            await asyncio.sleep(0.3)
            tools, _ = stand_in_tools()
            yield tools

        monkeypatch.setattr(cli, "open_recipe_tools", slow_tools)
        keys_of(service, monkeypatch)
        printed = run_command(data_dir, answers("Hello!"), "hello", tracer=tracing.from_environment())
        assert about_tracing(printed)[0].startswith("Tracing this session")
        assert service.checks == 1
    finally:
        service.close()


# ---------------------------------------------------------------- 9.3, 9.6 run without tracing


def test_run_without_tracing(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)
    printed = run_command(
        data_dir, search_and_answer(), "a low-carb Italian dinner", "thanks", options=["--no-tracing"], tracer=tracing.from_environment()
    )
    assert about_tracing(printed) == []
    assert service.checks == 0 and service.batches == 0


def test_run_without_tracing_when_the_command_makes_its_models(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)
    monkeypatch.setenv(S.API_KEY_VAR, "test-key-not-real")
    monkeypatch.setattr(cli, "make_models", lambda: answers("Hello!"))
    monkeypatch.setattr(cli, "make_illustrator", lambda paths, write: None)
    printed = run_command(data_dir, None, "hello", options=["--no-tracing"])
    assert about_tracing(printed) == [] and service.checks == 0 and service.batches == 0


def test_tracing_switched_off(data_dir, monkeypatch):
    """Scenario "Tracing switched off": a search and a choice, nothing sent, every turn off."""
    from tastyai.agents.orchestrator import Conversation

    reports = []
    send = Conversation.send

    async def keeping(self, text):
        turn = await send(self, text)
        reports.append(turn.trace)
        return turn

    sink = KeepingSink()
    orchestrator = scripted(
        understand("search", **ITALIAN), reply_text(), understand("present", chosen_id=QUICK_ID, **ITALIAN)
    )
    search = scripted(call("search_recipes", query="low carb italian"), submit((QUICK_ID, "fits")))
    monkeypatch.setattr(Conversation, "send", keeping)
    run_command(
        data_dir, Models(orchestrator=orchestrator, search=search), "dinner", "the first one",
        options=["--no-tracing"], tracer=Tracer(sink),
    )  # fmt: skip
    assert sink.records == [] and sink.sent == 0
    assert [r.status for r in reports] == ["off", "off"] and {r.reason for r in reports} == {"switched_off"}


# ---------------------------------------------------------------- 9.4 sending at the end


def test_ending_a_traced_session(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)
    run_command(data_dir, answers("Bye!"), "bye", tracer=tracing.from_environment())
    [root] = [s for s in service.spans if s.name == "turn"]
    assert root.attributes["langfuse.observation.output"] == "Bye!"


def test_the_program_is_interrupted(data_dir, service, monkeypatch):
    keys_of(service, monkeypatch)
    typed = ["hello"]

    def read(prompt):
        if typed:
            return typed.pop()
        raise KeyboardInterrupt

    printed = []
    cli.main(
        ["--data-dir", str(data_dir), "--no-memory"],
        models=answers("Hello!"),
        read=read,
        write=printed.append,
        tracer=tracing.from_environment(),
    )
    assert "\ntastyai> Hello!" in printed
    assert [s.name for s in service.spans if s.name == "turn"] == ["turn"]


def test_what_is_waiting_is_sent_once_at_the_end(data_dir):
    sink = KeepingSink()
    run_command(data_dir, answers("a", "b"), "one", "two", tracer=Tracer(sink))
    assert sink.sent == 1


# ---------------------------------------------------------------- 9.5 --metrics


def test_usage_after_a_reply(data_dir):
    printed = run_command(data_dir, search_and_answer(), "a low-carb Italian dinner", options=["--metrics"])
    reply = next(i for i, line in enumerate(printed) if line.startswith("\ntastyai> Good choice"))
    line = printed[reply + 1]
    assert line.startswith("[") and line.endswith("]")
    assert " s | 4 model calls | 480 input and 120 output tokens | " in line
    assert line.endswith("| 1 tool call]")


def test_totals_of_the_session(data_dir):
    printed = run_command(data_dir, answers("a", "b", "c"), "one", "two", "three", options=["--metrics"])
    lines = usage_lines(printed)
    assert len(lines) == 4
    assert lines[-1].startswith("[session: 3 turns | ")
    assert "| 3 model calls | 360 input and 90 output tokens | " in lines[-1]
    assert printed[-1] == lines[-1]


def test_an_incomplete_cost(data_dir):
    orchestrator = scripted(costing(understand("answer", reply="Hello!"), 0.0011), understand("answer", reply="Bye"))
    printed = run_command(data_dir, Models(orchestrator=orchestrator, search=scripted()), "hello", "bye", options=["--metrics"])
    first, second, total = usage_lines(printed)
    assert "| $0.0011 |" in first
    assert "| at least $0 |" in second
    assert "| at least $0.0011 |" in total


def test_without_the_option(data_dir):
    printed = run_command(data_dir, search_and_answer(), "a low-carb Italian dinner", "thanks")
    assert usage_lines(printed) == []


def test_the_usage_line():
    usage = Usage(model_calls=5, input_tokens=9120, output_tokens=410, cost_usd=0.0011, tool_calls=2, seconds=4.2)
    assert cli.usage_line(usage) == "[4.2 s | 5 model calls | 9,120 input and 410 output tokens | $0.0011 | 2 tool calls]"
    image = Usage(model_calls=1, cost_usd=0.009, image_requests=1, seconds=3.0, cost_complete=False)
    assert cli.usage_line(image) == "[3.0 s | 1 model call | 0 input and 0 output tokens | at least $0.0090 | 0 tool calls | 1 image request]"
    session = Usage(model_calls=2, turns=2, seconds=1.0)
    assert cli.usage_line(session, session=True).startswith("[session: 2 turns | 1.0 s | 2 model calls")
    assert cli.usage_line(Usage(cost_usd=0.0000039)).count("$0.000004") == 1
