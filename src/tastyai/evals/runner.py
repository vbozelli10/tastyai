"""Holds each case with the assistant, then checks and judges its replies (add-evaluation-suite, D4, D11, D14).

The runner takes everything it runs with as arguments (the models, the recipe tools, the
judge, the tracer), so the free tests run it with a scripted assistant, a scripted judge
and stand-in tools, and the command runs it with the real ones.

Cases run one after another. Before each case, what the run has spent is compared with
the cost cap; at or over it, no further case starts.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tastyai.agents.memory import MemoryStore
from tastyai.agents.orchestrator import Conversation, Illustrate, Turn
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tools import RecipeTools, ToolsUnavailable
from tastyai.agents.tracing import Record, TraceLabels, Tracer
from tastyai.data import settings as S
from tastyai.evals.cases import Case
from tastyai.evals.checks import CheckResult, TurnContext, run_checks
from tastyai.evals.judge import Calibration, Example, Judgement, calibrate, input_for, judge

log = logging.getLogger("tastyai.evals")


# ---------------------------------------------------------------------- what a run is made of


@dataclass
class Setup:
    """What the cases run with."""

    orchestrator: Any
    search: Any
    open_tools: Callable[[], AbstractAsyncContextManager[RecipeTools]]  # starts the recipe tools; may be called again
    catalog: dict[str, dict[str, Any]]  # the evaluation catalog, by id
    tracer: Tracer
    translator: Any | None = None
    judge: Any | None = None  # None: the checks without the judge
    illustrator: Callable[[Path], Illustrate] | None = None  # makes the image function of a case that asks for one


@dataclass
class TurnRun:
    session: int
    number: int
    say: str
    turn: Turn
    context: TurnContext
    checks: list[CheckResult] = field(default_factory=list)
    criteria: list[str] = field(default_factory=list)
    judgement: Judgement | None = None
    judge_cost: float = 0.0


@dataclass
class CaseRun:
    case: Case
    turns: list[TurnRun] = field(default_factory=list)
    error: str = ""  # why the case could not finish
    sessions: list[str] = field(default_factory=list)
    assistant_cost: float = 0.0  # the assistant's calls, the image left out
    image_cost: float = 0.0
    judge_cost: float = 0.0
    cost_complete: bool = True
    seconds: float = 0.0

    @property
    def id(self) -> str:
        return self.case.id

    @property
    def cost(self) -> float:
        return self.assistant_cost + self.image_cost + self.judge_cost

    @property
    def failed_rules(self) -> list[tuple[TurnRun, CheckResult]]:
        return [(t, c) for t in self.turns for c in t.checks if c.kind == "rule" and c.passed is False]

    @property
    def passed(self) -> bool:
        return not self.error and not self.failed_rules


@dataclass
class RunResult:
    run_id: str
    cases: list[CaseRun]
    not_run: list[str]  # cases the cost cap kept from starting
    max_cost: float
    calibration: Calibration | None = None
    calibration_cost: float = 0.0
    judged: bool = False

    @property
    def capped(self) -> bool:
        return bool(self.not_run)

    @property
    def spent(self) -> float:
        return self.calibration_cost + sum(c.cost for c in self.cases)


# ---------------------------------------------------------------------- the recipe tools


class ToolsHolder:
    """Keeps the recipe tools open for the whole run, and starts them again when they stopped."""

    def __init__(self, opener: Callable[[], AbstractAsyncContextManager[RecipeTools]]):
        self.opener = opener
        self.stack: AsyncExitStack | None = None
        self.tools: RecipeTools | None = None

    async def get(self) -> RecipeTools:
        if self.tools is None:
            stack = AsyncExitStack()
            self.tools = await stack.enter_async_context(self.opener())
            self.stack = stack
        return self.tools

    async def restart(self) -> RecipeTools:
        await self.close()
        return await self.get()

    async def restart_quietly(self) -> None:
        """Start the tools again after they stopped; when they cannot start, the next case finds out."""
        try:
            await self.restart()
        except Exception as e:
            log.warning("the recipe tools could not be started again: %s", e)
            await self.close()

    async def close(self) -> None:
        stack, self.stack, self.tools = self.stack, None, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception as e:  # a server that is gone may fail to close
                log.debug("the recipe tools did not close cleanly: %s", e)


def _lost_tools(record: Record | None) -> bool:
    """Whether a turn lost the connection to the recipe tools (a tool record that failed, not a tool error)."""
    return record is not None and any(r.status == "error" for r in record.find("tool"))


def _presented(turn: Turn, state: dict[str, Any]) -> str | None:
    """The recipe the turn presented in full: the one its present step chose, now the chosen recipe."""
    if turn.action != "present" or turn.record is None:
        return None
    steps = turn.record.find("step", "present")
    chosen = (steps[0].output or {}).get("chosen_id") if steps and isinstance(steps[0].output, dict) else None
    return chosen if chosen and state.get("chosen_id") == chosen else None


def _image_cost(record: Record | None) -> float:
    return sum(r.cost_usd or 0.0 for r in record.find("image")) if record is not None else 0.0


# ---------------------------------------------------------------------- one case


async def hold_case(case: Case, setup: Setup, tools: ToolsHolder, run_id: str, run_dir: Path) -> CaseRun:
    """Hold the conversation of one case; its checks and judgements are added by `judge_case`."""
    started = time.monotonic()
    result = CaseRun(case)
    memory = MemoryStore(run_dir / "memory" / f"{case.id}.sqlite3")
    tracer = setup.tracer.with_tags(S.EVAL_TRACE_TAG, f"run:{run_id}", f"case:{case.id}")
    illustrator = setup.illustrator(run_dir / "images") if case.image and setup.illustrator else None
    said: list[str] = []
    numbered = {id(m): n for _, n, m in case.messages()}
    try:
        for s, session in enumerate(case.sessions, start=1):
            current = await tools.get()
            agent = await SearchAgent.create(setup.search, current)
            conversation = Conversation(
                setup.orchestrator,
                agent.run,
                current,
                session_id=f"eval-{run_id}-{case.id}-{s}",
                translator=setup.translator,
                illustrator=illustrator,
                memory=memory,
                user=f"eval-{case.id}",
                tracer=tracer,
            )
            result.sessions.append(conversation.session_id)
            welcome = await conversation.start()
            result.assistant_cost += welcome.usage.cost_usd
            result.cost_complete &= welcome.usage.cost_complete
            previous: list[str] = []
            lists: list[list[str]] = []
            for message in session.messages:
                latest = list((await conversation.state()).get("last_suggested") or [])
                said.append(message.say)
                turn = await conversation.send(message.say)
                state = await conversation.state()
                context = TurnContext(
                    case=case,
                    session=s,
                    number=numbered[id(message)],
                    message=message,
                    turn=turn,
                    catalog=setup.catalog,
                    latest=latest,
                    previous=previous,
                    presented_id=_presented(turn, state),
                    said=list(said),
                    lists=list(lists),
                )
                if context.shown_ids:
                    previous = context.shown_ids
                    lists.append(context.shown_ids)
                result.turns.append(TurnRun(s, context.number, message.say, turn, context))
                images = _image_cost(turn.record)
                result.image_cost += images
                result.assistant_cost += turn.usage.cost_usd - images
                result.cost_complete &= turn.usage.cost_complete
                if _lost_tools(turn.record):
                    raise ToolsUnavailable("the recipe tools stopped answering")
    except ToolsUnavailable as e:
        result.error = str(e) or "the recipe tools stopped answering"
        await tools.restart_quietly()
    except Exception as e:  # a case that breaks is recorded, and the run goes on
        log.exception("case %s could not finish", case.id)
        result.error = f"{type(e).__name__}: {e}"[:500]
    result.seconds = time.monotonic() - started
    return result


async def judge_case(result: CaseRun, setup: Setup) -> None:
    """Run the checks of every turn, judge it, and record every result as a score on its trace (D11)."""
    tracer = setup.tracer
    history: dict[int, list[tuple[str, str]]] = {}
    for run in result.turns:
        run.checks = run_checks(run.context)
        earlier = history.setdefault(run.session, [])
        if setup.judge is not None:
            item = input_for(run.context, list(earlier))
            run.criteria = item.criteria
            if item.criteria:
                with tracer.turn("judge", TraceLabels(session_id=result.sessions[run.session - 1]), input=run.say) as root:
                    run.judgement = await judge(setup.judge, item)
                    root.put(output={c: (s.score if s else None) for c, s in run.judgement.scores.items()})
                usage = root.usage()
                run.judge_cost = usage.cost_usd
                result.judge_cost += usage.cost_usd
                result.cost_complete &= usage.cost_complete
        earlier.append((run.say, run.turn.reply))
        record = run.turn.record
        for check in run.checks:
            if check.passed is not None:
                tracer.score(f"check.{check.name}", check.passed, record=record, comment=check.reason)
        if run.judgement is not None:
            for criterion, score in run.judgement.scores.items():
                if score is not None:
                    tracer.score(f"judge.{criterion}", score.score, record=record, comment=score.reason)
    failed = "; ".join(f"{c.name}: {c.reason}" for _, c in result.failed_rules)[:500]
    for session_id in result.sessions:
        tracer.score("case.passed", result.passed, session_id=session_id, comment=result.error or failed)
        tracer.score("case.cost_usd", round(result.cost, 6), session_id=session_id)


# ---------------------------------------------------------------------- the run


async def run_cases(
    cases: list[Case],
    setup: Setup,
    *,
    run_id: str,
    run_dir: Path,
    max_cost: float = S.EVAL_MAX_COST_USD,
    examples: list[Example] | None = None,
    on_case: Callable[[CaseRun], None] | None = None,
    on_calibration: Callable[[Calibration], None] | None = None,
) -> RunResult:
    """Calibrate the judge (when there is one), then hold, check and judge each case, within the cost cap."""
    run = RunResult(run_id=run_id, cases=[], not_run=[], max_cost=max_cost, judged=setup.judge is not None)
    if setup.judge is not None and examples:
        labels = TraceLabels(session_id=f"eval-{run_id}-calibration")
        tracer = setup.tracer.with_tags(S.EVAL_TRACE_TAG, f"run:{run_id}")
        with tracer.turn("calibration", labels) as root:
            run.calibration = await calibrate(setup.judge, examples)
            root.put(output={"in_band": run.calibration.in_band, "examples": len(examples)})
        run.calibration_cost = root.usage().cost_usd
        if on_calibration:
            on_calibration(run.calibration)
    tools = ToolsHolder(setup.open_tools)
    try:
        await tools.get()  # a server that cannot start stops the run here (ToolsUnavailable)
        for n, case in enumerate(cases):
            if run.spent >= max_cost:
                run.not_run = [c.id for c in cases[n:]]
                break
            result = await hold_case(case, setup, tools, run_id, run_dir)
            await judge_case(result, setup)
            run.cases.append(result)
            if on_case:
                on_case(result)
    finally:
        await tools.close()
    return run

