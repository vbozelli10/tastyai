"""The record of what the assistant did for each message, and its sending to LangFuse (add-tracing).

A turn is recorded as a tree (design D3, D4):

    turn                          the message -> the reply
    ├─ understand                 a step of the turn's graph
    │   └─ orchestrator-understand   a model call
    ├─ search
    │   ├─ search-agent-run       the run of the search agent
    │   │   ├─ search-agent       a model call
    │   │   └─ search_recipes     a tool call
    ...

The five places that do work (`call_model`, `RecipeTools.call`, the image function,
`SearchAgent.run` and each node of the turn) open a record with `record(...)`. They
find the record of the running turn through a context variable, so nothing is passed
through their signatures. Outside a turn, `record(...)` records nothing.

The tree is always built, with tracing on or off: the usage a turn reports is read
from it (D7). A sink, when there is one, is told when each record opens and closes;
the LangFuse sink opens the matching observation. Nothing here ever raises into the
work it records (D11).

This is the only module that imports the LangFuse package, and only when tracing is on.
"""

from __future__ import annotations

import contextvars
import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

Kind = Literal["turn", "step", "agent", "model", "tool", "image", "span"]
# The type each kind has in LangFuse (D3). Types other than span and generation make it draw a graph.
LANGFUSE_TYPES: dict[str, str] = {
    "turn": "agent",
    "step": "chain",
    "agent": "agent",
    "model": "generation",
    "tool": "tool",
    "image": "generation",
    "span": "span",
}
TraceStatus = Literal["on", "off", "failed"]
_MISSING: Any = object()


# ---------------------------------------------------------------------- what a turn used (D7)


@dataclass(frozen=True)
class Usage:
    """What one turn (or a session) used. Read from the record of the turn, with tracing on or off."""

    model_calls: int = 0  # every model call: the orchestrator's, the search agent's, the translation's
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0  # the sum of the known costs, the image included
    cost_complete: bool = True  # False when an answer, or an image that was made, reported no cost
    tool_calls: int = 0
    image_requests: int = 0
    seconds: float = 0.0
    turns: int = 1  # how many turns this adds up; for the totals of a session

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            model_calls=self.model_calls + other.model_calls,
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost_usd=self.cost_usd + other.cost_usd,
            cost_complete=self.cost_complete and other.cost_complete,
            tool_calls=self.tool_calls + other.tool_calls,
            image_requests=self.image_requests + other.image_requests,
            seconds=self.seconds + other.seconds,
            turns=self.turns + other.turns,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 8),
            "cost_complete": self.cost_complete,
            "tool_calls": self.tool_calls,
            "image_requests": self.image_requests,
            "seconds": round(self.seconds, 3),
        }


NO_USAGE = Usage(turns=0)


@dataclass(frozen=True)
class TraceReport:
    """Whether a turn was traced, and the id of its trace (D7)."""

    status: TraceStatus = "off"
    reason: str = ""  # why it is off or failed: no_keys, missing_key, switched_off, rejected, unreachable, not_set, error
    trace_id: str = ""


@dataclass(frozen=True)
class TraceScore:
    """A score on the trace of a turn or on a session: a number, or a pass or fail (add-evaluation-suite D11)."""

    name: str
    value: float | bool
    comment: str = ""
    trace_id: str = ""  # on a turn: its trace, once it was sent
    session_id: str = ""  # on a session

    @property
    def kind(self) -> str:
        return "BOOLEAN" if isinstance(self.value, bool) else "NUMERIC"

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "value": self.value, "comment": self.comment}


# ---------------------------------------------------------------------- the record


def _clip(value: Any) -> Any:
    """Cut every text longer than the limit, inside lists and dicts too (D9)."""
    if isinstance(value, str):
        if len(value) > S.TRACE_MAX_TEXT_CHARS:
            return value[: S.TRACE_MAX_TEXT_CHARS] + S.TRACE_CUT_MARK
        return value
    if isinstance(value, dict):
        return {k: _clip(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clip(v) for v in value]
    return value


@dataclass
class Record:
    """One thing that was done: a turn, a step, a run of the search agent, a call, an image."""

    kind: str
    name: str
    tracer: Tracer
    parent: Record | None = None
    started: float = field(default_factory=time.time)  # wall clock, for the tracing service
    seconds: float = 0.0
    status: str = "ok"  # ok, error (the call failed) or tool_error (the tool answered with an error)
    error: str = ""
    input: Any = None
    output: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)
    model: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    answered: bool = False  # a model call that got an answer, or an image request that was billed
    requests: int = 0  # requests made to the image service
    children: list[Record] = field(default_factory=list)
    scores: list[TraceScore] = field(default_factory=list)  # on a root: what an evaluation found (add-evaluation-suite)
    handle: Any = None  # what the sink keeps for this record
    trace_id: str = ""  # on the root, once the sink has opened it
    sink_failed: bool = False  # on the root: the sink raised during this turn, nothing more is sent
    _clock: float = field(default_factory=time.monotonic, repr=False)

    # -- writing

    def put(self, *, input: Any = _MISSING, output: Any = _MISSING, **values: Any) -> None:
        """Set what the record holds. Texts are left out when content is off, and long ones cut."""
        content = self.tracer.content
        if input is not _MISSING:
            self.input = _clip(input) if content else None
        if output is not _MISSING:
            self.output = _clip(output) if content else None
        for key, value in values.items():
            if key in ("model", "input_tokens", "output_tokens", "cost_usd", "answered", "requests", "status", "error"):
                setattr(self, key, value)
            else:
                self.metadata[key] = value

    def fail(self, error: BaseException | str, status: str = "error") -> None:
        self.status = status
        self.error = error if isinstance(error, str) else f"{type(error).__name__}: {error}"[:500]

    # -- reading

    @property
    def root(self) -> Record:
        node = self
        while node.parent is not None:
            node = node.parent
        return node

    def walk(self) -> Iterator[Record]:
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, kind: str | None = None, name: str | None = None) -> list[Record]:
        return [r for r in self.walk() if (kind is None or r.kind == kind) and (name is None or r.name == name)]

    def names(self, kind: str | None = None) -> list[str]:
        """The names of the children of this record, in order (of one kind, when given)."""
        return [c.name for c in self.children if kind is None or c.kind == kind]

    def usage(self) -> Usage:
        """What the work under this record used (D6, D7)."""
        calls = self.find("model")
        images = self.find("image")
        known = [r.cost_usd for r in [*calls, *images] if r.cost_usd is not None]
        missing = any(r.answered and r.cost_usd is None for r in [*calls, *images])
        return Usage(
            model_calls=len(calls),
            input_tokens=sum(r.input_tokens or 0 for r in calls),
            output_tokens=sum(r.output_tokens or 0 for r in calls),
            cost_usd=sum(known),
            cost_complete=not missing,
            tool_calls=len(self.find("tool")),
            image_requests=sum(r.requests for r in images),
            seconds=self.seconds,
        )

    def as_dict(self) -> dict[str, Any]:
        """The tree as plain values, for a test or for a look at it."""
        return {
            "kind": self.kind,
            "name": self.name,
            "status": self.status,
            "error": self.error,
            "seconds": round(self.seconds, 4),
            "input": self.input,
            "output": self.output,
            "metadata": self.metadata,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "requests": self.requests,
            "children": [c.as_dict() for c in self.children],
        }


_current: contextvars.ContextVar[Record | None] = contextvars.ContextVar("tastyai_trace_record", default=None)


def current() -> Record | None:
    """The record open where this is called, or None outside a turn."""
    return _current.get()


@contextmanager
def record(kind: Kind, name: str, **values: Any) -> Iterator[Record | None]:
    """Record a piece of work under the record that is open, if any.

    Yields the record (to `put` what the work gave), or None outside a turn. An error
    raised by the work is recorded and raised again; an error of the recording is
    logged and never raised.
    """
    parent = _current.get()
    if parent is None:
        yield None
        return
    tracer = parent.tracer
    try:
        rec = Record(kind=kind, name=name, tracer=tracer, parent=parent)
        rec.put(**values)
        parent.children.append(rec)
        tracer._open(rec)
        token = _current.set(rec)
    except Exception as e:  # never break the work for its record
        tracer._failed(parent, "record", e)
        yield None
        return
    try:
        yield rec
    except BaseException as e:
        if rec.status == "ok":
            rec.fail(e)
        raise
    finally:
        _current.reset(token)
        rec.seconds = time.monotonic() - rec._clock
        tracer._close(rec)


def put(**values: Any) -> None:
    """Add values to the record open where this is called. Does nothing outside a turn."""
    rec = _current.get()
    if rec is not None:
        try:
            rec.put(**values)
        except Exception as e:
            rec.tracer._failed(rec, "put", e)


# ---------------------------------------------------------------------- the tracer


@dataclass(frozen=True)
class TraceLabels:
    """What groups the traces: the session, the person, the tags (D8)."""

    session_id: str
    user: str | None = None
    tags: tuple[str, ...] = (S.TRACE_TAG,)


class Sink(Protocol):
    """Where records go when they open and close."""

    def open(self, record: Record, labels: TraceLabels | None) -> None: ...  # labels for a root, else None

    def close(self, record: Record) -> None: ...

    def check(self, timeout_s: float) -> str: ...  # "" when the keys are accepted, else the reason

    def send(self, timeout_s: float) -> bool: ...  # True when everything waiting was sent in time

    def score(self, score: TraceScore) -> None: ...  # a score on a trace or a session (add-evaluation-suite D11)


class Tracer:
    """Records turns, and sends them through a sink when tracing is on.

    `Tracer()` records into memory only: the turns report their usage and that tracing
    is off. `content=False` leaves the texts and the person's name out (D9).
    """

    def __init__(
        self, sink: Sink | None = None, *, content: bool = True, reason: str = "not_set", tags: tuple[str, ...] = ()
    ):
        self.sink = sink
        self.content = content
        self.reason = "" if sink is not None else reason  # why tracing is off
        self.checked = False
        self.tags = tags  # added to the tags of every trace (an evaluation marks its own: add-evaluation-suite D11)
        self.scores: list[TraceScore] = []  # the scores on sessions; those on a turn are kept on its record
        self._score_failed = False

    def with_tags(self, *tags: str) -> Tracer:
        """A tracer that sends through the same sink, its traces carrying these tags too."""
        other = Tracer(self.sink, content=self.content, reason=self.reason, tags=self.tags + tags)
        other.checked = self.checked
        return other

    def score(
        self, name: str, value: float | bool, *, record: Record | None = None, session_id: str = "", comment: str = ""
    ) -> TraceScore:
        """Record a score on the trace of a turn (`record`) or on a session. Kept here; sent when tracing is on.

        A score that cannot be sent is logged once and never raises (add-evaluation-suite D11).
        """
        trace_id = record.root.trace_id if record is not None else ""
        score = TraceScore(name, value, comment, trace_id=trace_id, session_id="" if record is not None else session_id)
        if record is not None:
            record.scores.append(score)
        else:
            self.scores.append(score)
        sink = self.sink
        if sink is None or not (score.trace_id or score.session_id) or (record is not None and record.root.sink_failed):
            return score
        try:
            sink.score(score)
        except Exception as e:
            if not self._score_failed:
                log.warning("scores not sent: %s: %s", type(e).__name__, e)
            self._score_failed = True
        return score

    @property
    def on(self) -> bool:
        return self.sink is not None

    def switch_off(self, reason: str) -> None:
        if self.sink is not None:  # the caller says so to the person; here, only for the verbose log
            log.info("tracing is off: %s", reason)
        self.sink = None
        self.reason = reason

    # -- the keys and the end (D10, D12)

    def check(self) -> str:
        """Check once that the tracing service accepts the keys. Switches tracing off when it does not.

        Returns "" when tracing is on after the check, else why it is off. Waits at most
        `TRACE_CHECK_TIMEOUT_S` seconds, whatever the package does.
        """
        if self.sink is None or self.checked:
            return self.reason if self.sink is None else ""
        self.checked = True
        outcome: list[str] = []
        sink = self.sink

        def run() -> None:
            try:
                outcome.append(sink.check(S.TRACE_CHECK_TIMEOUT_S))
            except Exception as e:
                log.debug("tracing check raised: %s", e)
                outcome.append("unreachable")

        worker = threading.Thread(target=run, name="tastyai-trace-check", daemon=True)
        worker.start()
        worker.join(S.TRACE_CHECK_TIMEOUT_S)
        reason = outcome[0] if outcome else "unreachable"
        if reason:
            self.switch_off(reason)
        return reason

    def send(self, timeout_s: float = S.TRACE_SEND_TIMEOUT_S) -> bool:
        """Send what is waiting, for at most `timeout_s` seconds. True when it was all sent."""
        sink = self.sink
        if sink is None:
            return True
        done: list[bool] = []

        def run() -> None:
            try:
                done.append(bool(sink.send(timeout_s)))
            except Exception as e:
                log.warning("traces not sent: %s", e)
                done.append(False)

        worker = threading.Thread(target=run, name="tastyai-trace-send", daemon=True)
        worker.start()
        worker.join(timeout_s)
        if not done:
            log.warning("traces not sent within %g seconds", timeout_s)
        return bool(done and done[0])

    # -- a turn

    @contextmanager
    def turn(self, name: str, labels: TraceLabels, *, input: Any = _MISSING) -> Iterator[Record]:
        """Record one turn (or the start of a session) as the root of a trace.

        The record is built whatever happens to the sink. Read `report(record)` and
        `record.usage()` once the block has ended.
        """
        root = Record(kind="turn", name=name, tracer=self)
        if input is not _MISSING:
            root.put(input=input)
        if self.tags:
            labels = TraceLabels(session_id=labels.session_id, user=labels.user, tags=labels.tags + self.tags)
        if not self.content:
            labels = TraceLabels(session_id=labels.session_id, user=None, tags=labels.tags)
        if self.sink is not None:
            try:
                self.sink.open(root, labels)
            except Exception as e:
                self._failed(root, "open", e)
        token = _current.set(root)
        try:
            yield root
        except BaseException as e:
            if root.status == "ok":
                root.fail(e)
            raise
        finally:
            _current.reset(token)
            root.seconds = time.monotonic() - root._clock
            try:
                root.metadata["usage"] = root.usage().as_dict()  # the totals of the turn, on its trace (D7)
            except Exception as e:
                log.debug("usage of the turn not recorded: %s", e)
            self._close(root)

    def report(self, root: Record) -> TraceReport:
        if root.sink_failed:
            return TraceReport(status="failed", reason="error", trace_id=root.trace_id)
        if self.sink is None:
            return TraceReport(status="off", reason=self.reason)
        return TraceReport(status="on", trace_id=root.trace_id)

    # -- what `record` calls; never raises

    def _open(self, rec: Record) -> None:
        if self.sink is None or rec.root.sink_failed:
            return
        try:
            self.sink.open(rec, None)
        except Exception as e:
            self._failed(rec, "open", e)

    def _close(self, rec: Record) -> None:
        if self.sink is None or rec.handle is None:
            return  # nothing was opened for it
        try:
            self.sink.close(rec)
        except Exception as e:
            self._failed(rec, "close", e)

    def _failed(self, rec: Record, what: str, error: Exception) -> None:
        root = rec.root
        if not root.sink_failed:  # one line for a turn
            log.warning("tracing failed (%s %s): %s: %s", what, rec.name, type(error).__name__, error)
        root.sink_failed = True


# ---------------------------------------------------------------------- the environment (D10, D15)


def content_on() -> bool:
    return os.environ.get(S.TRACE_CONTENT_VAR, "").strip().lower() not in ("off", "false", "0", "no")


def from_environment(*, switched_off: bool = False, environment: str | None = None) -> Tracer:
    """The tracer the environment asks for: LangFuse when both keys are set, else one that records only.

    The keys are not checked here: `Tracer.check()` does that, once. `environment` names the
    LangFuse environment of every trace (an evaluation uses its own; add-evaluation-suite D11).
    """
    content = content_on()
    if switched_off:
        return Tracer(content=content, reason="switched_off")
    public = os.environ.get(S.TRACE_PUBLIC_KEY_VAR, "").strip()
    secret = os.environ.get(S.TRACE_SECRET_KEY_VAR, "").strip()
    if not public and not secret:
        return Tracer(content=content, reason="no_keys")
    if not public or not secret:
        missing = S.TRACE_SECRET_KEY_VAR if public else S.TRACE_PUBLIC_KEY_VAR
        return Tracer(content=content, reason=f"missing_key:{missing}")
    base_url = os.environ.get(S.TRACE_BASE_URL_VAR, "").strip() or None
    try:
        sink = LangfuseSink(public, secret, base_url, **({"environment": environment} if environment else {}))
    except Exception as e:
        log.warning("tracing is off: the LangFuse client could not be created: %s", e)
        return Tracer(content=content, reason="error")
    return Tracer(sink, content=content)


REASONS = {
    "no_keys": "no LangFuse keys are set",
    "switched_off": "it was switched off",
    "rejected": "LangFuse refused the keys",
    "unreachable": "LangFuse could not be reached",
    "not_set": "nothing to trace with was given",
    "error": "the LangFuse client failed",
}


def describe_reason(reason: str) -> str:
    """The reason tracing is off, in words."""
    if reason.startswith("missing_key:"):
        return f"{reason.split(':', 1)[1]} is not set"
    return REASONS.get(reason, reason)


# ---------------------------------------------------------------------- the LangFuse sink


class LangfuseSink:
    """Opens an observation in LangFuse for each record, as the current one, and ends it on close.

    Each observation is opened as the current one of OpenTelemetry, inside the same
    `with` block as its record, so its children (also those in other asyncio tasks)
    find it as their parent, and the session and person set on the root reach them all.
    """

    def __init__(self, public_key: str, secret_key: str, base_url: str | None = None, **options: Any):
        from langfuse import Langfuse
        from langfuse.span_filter import is_langfuse_span

        # Only the records of this module are sent. By default the package also sends the
        # spans other libraries make with `gen_ai.*` attributes: the MCP client makes one
        # for each tool call, which showed every tool call twice (found in the live run).
        options.setdefault("should_export_span", is_langfuse_span)
        self.client = Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            base_url=base_url,
            timeout=S.TRACE_CHECK_TIMEOUT_S,
            **options,
        )

    def open(self, record: Record, labels: TraceLabels | None) -> None:
        from langfuse import propagate_attributes

        managers: list[Any] = []
        if labels is not None:
            attributes = propagate_attributes(
                session_id=labels.session_id,
                user_id=labels.user,
                tags=list(labels.tags),
                trace_name=record.name,
            )
            attributes.__enter__()
            managers.append(attributes)
        try:
            values: dict[str, Any] = {"name": record.name, "as_type": LANGFUSE_TYPES.get(record.kind, "span")}
            if record.input is not None:
                values["input"] = record.input
            if record.model:
                values["model"] = record.model
            observation_manager = self.client.start_as_current_observation(**values)
            observation = observation_manager.__enter__()
        except Exception:
            for manager in reversed(managers):
                manager.__exit__(None, None, None)
            raise
        managers.append(observation_manager)
        record.handle = (observation, managers)
        if labels is not None:
            record.trace_id = observation.trace_id

    def close(self, record: Record) -> None:
        observation, managers = record.handle
        record.handle = None
        try:
            values: dict[str, Any] = {}
            if record.output is not None:
                values["output"] = record.output
            if record.input is not None:
                values["input"] = record.input
            if record.metadata:
                values["metadata"] = record.metadata
            if record.model:
                values["model"] = record.model
            if record.kind in ("model", "image"):
                if record.input_tokens is not None or record.output_tokens is not None:
                    values["usage_details"] = {
                        "input": int(record.input_tokens or 0),
                        "output": int(record.output_tokens or 0),
                    }
                if record.cost_usd is not None:
                    values["cost_details"] = {"total": float(record.cost_usd)}
            if record.status != "ok":
                values["level"] = "ERROR" if record.status == "error" else "WARNING"
                values["status_message"] = record.error or record.status
            if values:
                observation.update(**values)
        finally:
            for manager in reversed(managers):
                manager.__exit__(None, None, None)

    def check(self, timeout_s: float) -> str:
        try:
            ok = self.client.auth_check()
        except Exception as e:
            status = getattr(e, "status_code", None)
            log.debug("tracing check failed: %s: %s", type(e).__name__, e)
            return "rejected" if status in (401, 403) else "unreachable"
        return "" if ok else "rejected"

    def send(self, timeout_s: float) -> bool:
        self.client.flush()
        return True

    def score(self, score: TraceScore) -> None:
        self.client.create_score(
            name=score.name,
            value=float(score.value),
            trace_id=score.trace_id or None,
            session_id=score.session_id or None,
            data_type=score.kind,
            comment=score.comment or None,
        )

    def trace_url(self, trace_id: str) -> str | None:
        try:
            return self.client.get_trace_url(trace_id=trace_id)
        except Exception:
            return None
