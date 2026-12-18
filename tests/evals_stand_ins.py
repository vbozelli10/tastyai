"""Stand-ins for running the evaluation without spending (add-evaluation-suite D17).

A scripted assistant, a scripted judge that answers whatever criteria it is asked for,
stand-in recipe tools that can be started again, and small cases on the hand-written rows.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from tastyai.agents.image import Illustrator
from tastyai.agents.tracing import Tracer
from tastyai.evals.cases import parse_cases
from tastyai.evals.runner import Setup
from tests.conftest import QUICK_ID, TIE_ID
from tests.images import KEY, Service, picture
from tests.scripted import call, reply_text, scripted, submit, understand
from tests.traced import ROWS, costing, stand_in_tools

ITALIAN = {"description": "low-carb Italian dinner", "low_carb": True}


def judge_answer(score: int = 4):
    """A judge reply that scores every criterion it was asked for."""

    def reply(messages):
        asked = messages[-1].content.rsplit("Judge these criteria: ", 1)[1].rstrip(".").split(", ")
        return call("record_judgement", **{c: {"reason": f"{c} looks right", "score": score} for c in asked})

    return reply


def judge_model(turns: int = 40, score: int = 4):
    return scripted(*[judge_answer(score) for _ in range(turns)])


def search_case(case_id: str = "italian", image: bool = False) -> dict[str, Any]:
    return {
        "id": case_id, "language": "en", "about": "a low-carb Italian dinner, then the first one", "image": image,
        "sessions": [{"messages": [
            {"say": "a low-carb Italian dinner", "states": {"diet": ["low_carb"]},
             "expect": {"action": "search", "recipes": {"min": 1, "max": 5}}},
            {"say": "the first one", "expect": {"action": "present", "chosen": 1}},
        ]}],
    }  # fmt: skip


def search_replies(cost: float | None = None) -> list[Any]:
    """The orchestrator's replies for `search_case`."""
    replies = [understand("search", **ITALIAN), reply_text(), understand("present", chosen_id=QUICK_ID, **ITALIAN)]
    return [costing(r, cost) for r in replies] if cost is not None else replies


def hello_case(case_id: str) -> dict[str, Any]:
    return {"id": case_id, "language": "en", "about": "a greeting",
            "sessions": [{"messages": [{"say": "hello there", "expect": {"action": "answer"}}]}]}  # fmt: skip


def hello_reply(cost: float | None = None):
    reply = understand("answer", reply="Hello! I can help you find a recipe from the catalog for any meal you like.")
    return costing(reply, cost) if cost is not None else reply


def searcher(times: int = 1):
    """The search agent's model: one search and one submit, `times` times."""
    replies = []
    for _ in range(times):
        replies += [call("search_recipes", query="low carb italian"), submit((QUICK_ID, "fits"), (TIE_ID, "fits"))]
    return scripted(*replies)


class Opener:
    """Starts stand-in recipe tools; `gone` for the first `broken` starts. Counts the starts."""

    def __init__(self, broken: int = 0, fail_to_start: bool = False):
        self.broken = broken
        self.fail_to_start = fail_to_start
        self.starts = 0

    @asynccontextmanager
    async def __call__(self):
        from tastyai.agents.tools import ToolsUnavailable

        self.starts += 1
        if self.fail_to_start:
            raise ToolsUnavailable("The recipes MCP server could not be started: stand-in")
        tools, _ = stand_in_tools(gone=self.starts <= self.broken)
        yield tools


def illustrator_factory(service: Service | None = None):
    service = service or Service(picture())
    return lambda folder: Illustrator(KEY, Path(folder), transport=service.transport)


def setup(orchestrator, search=None, *, judge=None, tracer=None, opener=None, illustrator=None) -> Setup:
    return Setup(
        orchestrator=orchestrator,
        search=search or searcher(),
        open_tools=opener or Opener(),
        catalog=dict(ROWS),
        tracer=tracer or Tracer(),
        judge=judge,
        illustrator=illustrator,
    )


def cases(*raw):
    return parse_cases(list(raw))
