"""The evaluation cases: what is said, and what is expected of each reply (add-evaluation-suite, design D1, D2).

The cases live in `evals/cases.yaml`, written by hand and reviewed with the code. A
file that does not fit these records is refused before any model is called, with the
case and the field named.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from tastyai.data import settings as S

Language = Literal["en", "es", "pt"]
Diet = Literal["low_carb", "vegetarian", "dairy_free"]
# The actions a turn reports (records.Action): what a message can expect.
Action = Literal["answer", "ask", "search", "present", "compare", "memory", "decline"]
Criterion = Literal["relevance", "faithfulness", "language", "conversation"]
CASE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CASES_FILE = S.EVALS_DIR / "cases.yaml"


class CasesError(ValueError):
    """The cases file cannot be used. The message names the case and the field."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Constraints(_Strict):
    """What the person stated: diet restrictions, ingredients to avoid, a time limit."""

    diet: tuple[Diet, ...] = ()
    avoid: tuple[str, ...] = ()
    max_minutes: int | None = Field(default=None, ge=1)

    @property
    def empty(self) -> bool:
        return not self.diet and not self.avoid and self.max_minutes is None


class Range(_Strict):
    min: int = Field(default=0, ge=0)
    max: int = Field(default=S.MAX_RECIPES_WANTED, ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> Range:
        if self.min > self.max:
            raise ValueError("min is larger than max")
        return self


class Expect(_Strict):
    """What a reply is expected to do. Each key that is given is a check of the expected behaviour (D6)."""

    action: Action | None = None
    question: bool = False  # one clarifying question and no search: the action ask
    language: Language | None = None  # the case's language when not given
    recipes: Range | None = None  # how many recipes are shown
    quicker: bool = False  # every recipe shown is quicker than the quickest of the previous search
    compared: tuple[int, ...] | None = None  # positions in the order shown, counted from 1
    chosen: int | None = Field(default=None, ge=1)  # the position of the recipe presented
    remembers: Constraints | None = None  # the search brief of this turn holds these
    lacks: Constraints | None = None  # the search brief of this turn does not hold these
    forgets: bool = False  # the message asked to forget, and the memory was saved

    @model_validator(mode="after")
    def _positions(self) -> Expect:
        if self.compared is not None and (len(self.compared) < 2 or any(p < 1 for p in self.compared)):
            raise ValueError("compared needs two or more positions, each 1 or more")
        if self.question and self.action not in (None, "ask"):
            raise ValueError("question expects the action ask")
        return self


class Message(_Strict):
    say: str = Field(min_length=1)
    expect: Expect = Field(default_factory=Expect)
    states: Constraints | None = None  # constraints the person states in this message, from here on
    drops: Constraints | None = None  # constraints the person takes back in this message (diet and avoid)
    query: str | None = None  # the search text the evaluation catalog is built from; the message when not given
    skip_judge: tuple[Criterion, ...] = ()


class Session(_Strict):
    messages: tuple[Message, ...] = Field(min_length=1)


class Case(_Strict):
    id: str
    language: Language
    about: str = Field(min_length=1)
    image: bool = False  # only these cases ask for the image of a chosen recipe
    person: Constraints = Field(default_factory=Constraints)  # stated before the first message
    extra_ids: tuple[str, ...] = ()  # recipes the evaluation catalog must hold for this case
    sessions: tuple[Session, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _id(self) -> Case:
        if not CASE_ID.match(self.id):
            raise ValueError("id must be lowercase words joined by hyphens")
        return self

    @property
    def turns(self) -> int:
        return sum(len(s.messages) for s in self.sessions)

    def messages(self) -> list[tuple[int, int, Message]]:
        """(session number, message number in the case, message), both counted from 1."""
        out, n = [], 0
        for s, session in enumerate(self.sessions, start=1):
            for message in session.messages:
                n += 1
                out.append((s, n, message))
        return out

    def constraints_at(self, number: int) -> Constraints:
        """What the person has stated by message `number` (counted from 1 over the case), that message included."""
        diet, avoid, limit = list(self.person.diet), list(self.person.avoid), self.person.max_minutes
        for _, n, message in self.messages():
            if n > number:
                break
            if message.states is not None:
                diet += [d for d in message.states.diet if d not in diet]
                avoid += [a for a in message.states.avoid if a not in avoid]
                if message.states.max_minutes is not None:
                    limit = message.states.max_minutes
            if message.drops is not None:
                diet = [d for d in diet if d not in message.drops.diet]
                avoid = [a for a in avoid if a not in message.drops.avoid]
                if message.drops.max_minutes is not None:
                    limit = None
        return Constraints(diet=tuple(diet), avoid=tuple(avoid), max_minutes=limit)


def _where(loc: tuple[Any, ...]) -> str:
    """A field's place, as `sessions[1].messages[2].expect.action` (positions counted from 1)."""
    text = ""
    for item in loc:
        text += f"[{item + 1}]" if isinstance(item, int) else ("." if text else "") + str(item)
    return text or "(the case)"


def parse_cases(raw: Any) -> list[Case]:
    """Read cases from plain values. Raises CasesError naming the case and the field."""
    if not isinstance(raw, list) or not raw:
        raise CasesError("the cases file must hold a list of cases")
    cases: list[Case] = []
    seen: set[str] = set()
    for n, item in enumerate(raw, start=1):
        name = item.get("id") if isinstance(item, dict) and item.get("id") else f"number {n}"
        try:
            case = Case.model_validate(item)
        except ValidationError as e:
            err = e.errors()[0]
            raise CasesError(f"case {name}: {_where(err['loc'])}: {err['msg']}") from None
        if case.id in seen:
            raise CasesError(f"case {case.id}: id: two cases have this id")
        seen.add(case.id)
        cases.append(case)
    return cases


def load_cases(path: Path = CASES_FILE) -> list[Case]:
    import yaml

    if not path.exists():
        raise CasesError(f"the cases file is missing: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise CasesError(f"the cases file is not valid YAML: {e}") from None
    return parse_cases(raw)


def select(cases: list[Case], ids: list[str] | None) -> list[Case]:
    """The cases named, in the file's order. Raises CasesError naming an id that does not exist."""
    if not ids:
        return list(cases)
    known = {c.id for c in cases}
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise CasesError(f"no case has the id {', '.join(unknown)}")
    wanted = set(ids)
    return [c for c in cases if c.id in wanted]
