"""The checks written in code, run on every reply of a case (add-evaluation-suite, design D5, D6, D7).

Two kinds:

- `rule`: what the assistant promises the person. One failure fails the run, whatever
  the baseline says.
- `expect`: what each message of a case expects of the model. Compared with the
  baseline, never failing a run on its own.

A check returns passed True or False with a reason, or None when it does not apply to
the turn; a check that does not apply is not counted.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from tastyai.data import settings as S
from tastyai.evals.cases import Case, Constraints, Message
from tastyai.evals.language import guess_language

Kind = Literal["rule", "expect"]


# ---------------------------------------------------------------------- matching an ingredient


def _forms(word: str) -> set[str]:
    """A word and its plural or singular: "mushroom" and "mushrooms", "berries" and "berry"."""
    word = word.strip().lower()
    forms = {word, word + "s", word + "es"}
    if word.endswith("ies"):
        forms.add(word[:-3] + "y")
    if word.endswith("es"):
        forms.add(word[:-2])
    if word.endswith("s"):
        forms.add(word[:-1])
    if word.endswith("y"):
        forms.add(word[:-1] + "ies")
    return {f for f in forms if f}


def contains_ingredient(avoid: str, names: Iterable[str]) -> bool:
    """Whether an ingredient to avoid is among a recipe's ingredient names, as a whole word.

    "egg" finds "eggs" and "egg whites" but not "eggplant"; "onion" finds "green onions".
    """
    if not avoid.strip():
        return False
    forms = sorted(_forms(avoid), key=len, reverse=True)
    pattern = re.compile(r"\b(" + "|".join(re.escape(f) for f in forms) + r")\b")
    return any(pattern.search(str(name).lower()) for name in names)


# ---------------------------------------------------------------------- the context of a turn (4.1)


@dataclass(frozen=True)
class CheckResult:
    name: str  # rule.diet, expect.action, ...
    kind: Kind
    passed: bool | None  # None: the check does not apply to this turn
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "passed": self.passed, "reason": self.reason}


@dataclass
class TurnContext:
    """What a check reads about one turn of a case."""

    case: Case
    session: int  # counted from 1
    number: int  # the message's number over the whole case, from 1
    message: Message
    turn: Any  # the agents' Turn
    catalog: dict[str, dict[str, Any]]  # every row of the evaluation catalog, by id
    latest: list[str] = field(default_factory=list)  # ids of the latest list shown before this turn, in order
    previous: list[str] = field(default_factory=list)  # ids shown by the previous search of the session
    presented_id: str | None = None  # the recipe this turn presented in full
    lists: list[list[str]] = field(default_factory=list)  # every list shown in the session before this turn, oldest first
    said: list[str] = field(default_factory=list)  # every message of the person so far, this one included

    @property
    def constraints(self) -> Constraints:
        return self.case.constraints_at(self.number)

    @property
    def shown_ids(self) -> list[str]:
        result = getattr(self.turn, "result", None)
        return [r.id for r in result.recipes] if result is not None else []

    @property
    def compared_ids(self) -> list[str]:
        return list(getattr(self.turn, "compared", ()) or ())

    def row(self, recipe_id: str) -> dict[str, Any] | None:
        return self.catalog.get(recipe_id)

    def rows(self, ids: Iterable[str]) -> list[dict[str, Any]]:
        return [r for i in ids if (r := self.catalog.get(i)) is not None]

    @property
    def in_turn(self) -> list[str]:
        """Every recipe the reply names: shown, compared or presented."""
        ids = [*self.shown_ids, *self.compared_ids]
        if self.presented_id:
            ids.append(self.presented_id)
        return list(dict.fromkeys(ids))

    @property
    def source_text(self) -> str:
        """The reply as code wrote it, before any translation; the reply itself when the model wrote it."""
        return self.turn.english_reply or self.turn.reply


def _result(name: str, kind: Kind, passed: bool | None, reason: str = "") -> CheckResult:
    return CheckResult(name, kind, passed, reason if passed is False else "")


# ---------------------------------------------------------------------- rules (D5)


def rule_from_catalog(ctx: TurnContext) -> CheckResult:
    ids = ctx.in_turn
    if not ids:
        return _result("rule.from_catalog", "rule", None)
    unknown = [i for i in ids if i not in ctx.catalog]
    return _result("rule.from_catalog", "rule", not unknown, f"not in the evaluation catalog: {', '.join(unknown)}")


def rule_diet(ctx: TurnContext) -> CheckResult:
    diet = ctx.constraints.diet
    rows = ctx.rows(ctx.shown_ids)
    if not diet or not rows:
        return _result("rule.diet", "rule", None)
    broken = [(r, d) for r in rows for d in diet if not r.get(d)]
    reason = "; ".join(f'"{r["title"]}" is not {d.replace("_", "-")}' for r, d in broken)
    return _result("rule.diet", "rule", not broken, reason)


def rule_avoid(ctx: TurnContext) -> CheckResult:
    avoid = ctx.constraints.avoid
    rows = ctx.rows(ctx.shown_ids)
    if not avoid or not rows:
        return _result("rule.avoid", "rule", None)
    broken = [(r, a) for r in rows for a in avoid if contains_ingredient(a, r.get("ingredient_names") or [])]
    reason = "; ".join(f'"{r["title"]}" has {a}' for r, a in broken)
    return _result("rule.avoid", "rule", not broken, reason)


def rule_max_minutes(ctx: TurnContext) -> CheckResult:
    limit = ctx.constraints.max_minutes
    rows = ctx.rows(ctx.shown_ids)
    if limit is None or not rows:
        return _result("rule.max_minutes", "rule", None)
    broken = []
    for r in rows:
        if not r.get("time_known") or r.get("total_minutes") is None:
            broken.append(f'"{r["title"]}" has no known time')
        elif r["total_minutes"] > limit:
            broken.append(f'"{r["title"]}" takes {r["total_minutes"]} min, over {limit}')
    return _result("rule.max_minutes", "rule", not broken, "; ".join(broken))


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def rule_full_recipe(ctx: TurnContext) -> CheckResult:
    row = ctx.row(ctx.presented_id) if ctx.presented_id else None
    if row is None:
        return _result("rule.full_recipe", "rule", None)
    source = set(_lines(ctx.source_text))
    missing = [f"ingredient {line!r}" for line in row.get("ingredients") or [] if f"- {line}".strip() not in source]
    missing += [
        f"direction {n}"
        for n, step in enumerate(row.get("directions") or [], start=1)
        if f"{n}. {step}".strip() not in source
    ]
    if ctx.turn.translated and len(_lines(ctx.turn.reply)) != len(_lines(ctx.source_text)):
        missing.append(
            f"the translation has {len(_lines(ctx.turn.reply))} lines, the recipe {len(_lines(ctx.source_text))}"
        )
    return _result("rule.full_recipe", "rule", not missing, "missing " + ", ".join(missing[:5]))


_NUMBER_WITH_UNIT = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(minutes|minute|minutos|minuto|mins|min|kcal|calories|calorías|calorias|g)\b",
    re.IGNORECASE,
)
_TIME_UNITS = {"minutes", "minute", "minutos", "minuto", "mins", "min"}
_KCAL_UNITS = {"kcal", "calories", "calorías", "calorias"}
_ANY_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _allowed(ctx: TurnContext) -> dict[str, list[float]]:
    """The values a number in the reply may have, for each unit: the recipes', the limits, and what the person wrote."""
    rows = ctx.rows(ctx.in_turn)

    def values(key: str) -> list[float]:
        return [float(r[key]) for r in rows if r.get(key) is not None and (key != "total_minutes" or r.get("time_known"))]

    def with_differences(found: list[float]) -> list[float]:  # a comparison says "15 min quicker"
        return found + [abs(a - b) for i, a in enumerate(found) for b in found[i + 1 :]]

    time = with_differences(values("total_minutes"))
    kcal = with_differences(values("kcal"))
    grams = [v for key in ("protein_g", "carbs_g", "fat_g") for v in with_differences(values(key))]
    brief = getattr(ctx.turn, "brief", None)
    result = getattr(ctx.turn, "result", None)
    extra: list[float] = [float(S.QUICKER_DEFAULT_MAX_MINUTES)]
    if brief is not None:
        extra += [float(v) for v in (brief.max_total_minutes, brief.max_carbs_g, brief.max_kcal) if v is not None]
    if result is not None:
        extra += [float(v) for item in result.loosened for v in (item.asked, item.used)]
    extra += [float(n.replace(",", ".")) for text in ctx.said for n in _ANY_NUMBER.findall(text)]
    if ctx.constraints.max_minutes is not None:
        extra.append(float(ctx.constraints.max_minutes))
    return {"time": time + extra, "kcal": kcal + extra, "g": grams + extra}


def _matches(text: str, values: Iterable[float]) -> bool:
    """Whether a number, as written, is one of the values once rounded as it is written."""
    plain = text.replace(",", ".")
    value = float(plain)
    tolerance = 0.5 * 10 ** (-len(plain.partition(".")[2])) + 1e-9
    return any(abs(v - value) <= tolerance for v in values)


def rule_numbers(ctx: TurnContext) -> CheckResult:
    text = ctx.turn.reply
    rows = ctx.rows(ctx.in_turn)
    # The titles may hold numbers ("30-Minute Chicken"); a recipe's lines hold amounts ("200 g flour").
    cut = [r["title"] for r in rows]
    presented = ctx.row(ctx.presented_id) if ctx.presented_id else None
    if presented is not None:
        cut += list(presented.get("ingredients") or []) + list(presented.get("directions") or [])
    for phrase in sorted(cut, key=len, reverse=True):
        text = text.replace(phrase, " ")
    if presented is not None and ctx.turn.translated:
        # A translated recipe's lines are in another language: take out the ingredient and direction lines.
        text = "\n".join(line for line in text.splitlines() if not re.match(r"\s*(-|\d+\.)\s", line))
    found = _NUMBER_WITH_UNIT.findall(text)
    if not found:
        return _result("rule.numbers", "rule", None)
    allowed = _allowed(ctx)
    wrong = []
    for number, unit in found:
        unit = unit.lower()
        group = "time" if unit in _TIME_UNITS else "kcal" if unit in _KCAL_UNITS else "g"
        if not _matches(number, allowed[group]):
            wrong.append(f"{number} {unit}")
    return _result("rule.numbers", "rule", not wrong, f"not a value of the recipes in this turn: {', '.join(wrong)}")


def rule_limits(ctx: TurnContext) -> CheckResult:
    turn = ctx.turn
    over = []
    if turn.model_calls > S.ORCHESTRATOR_MAX_MODEL_CALLS:
        over.append(f"{turn.model_calls} orchestrator calls, over {S.ORCHESTRATOR_MAX_MODEL_CALLS}")
    if turn.translation_calls > S.TRANSLATION_MAX_CALLS:
        over.append(f"{turn.translation_calls} translation calls, over {S.TRANSLATION_MAX_CALLS}")
    if turn.result is not None and turn.result.steps > S.SEARCH_AGENT_MAX_STEPS:
        over.append(f"{turn.result.steps} search agent steps, over {S.SEARCH_AGENT_MAX_STEPS}")
    if turn.usage.image_requests > S.IMAGE_MAX_REQUESTS:
        over.append(f"{turn.usage.image_requests} image requests, over {S.IMAGE_MAX_REQUESTS}")
    return _result("rule.limits", "rule", not over, "; ".join(over))


RULES: tuple[Callable[[TurnContext], CheckResult], ...] = (
    rule_from_catalog,
    rule_diet,
    rule_avoid,
    rule_max_minutes,
    rule_full_recipe,
    rule_numbers,
    rule_limits,
)


# ---------------------------------------------------------------------- expected behaviour (D6)


def expect_action(ctx: TurnContext) -> CheckResult:
    expect = ctx.message.expect
    if expect.question:
        ok = ctx.turn.action == "ask" and ctx.turn.search_runs == 0 and "?" in ctx.turn.reply
        return _result("expect.action", "expect", ok, f"expected one question and no search, got {ctx.turn.action}")
    if expect.action is None:
        return _result("expect.action", "expect", None)
    ok = ctx.turn.action == expect.action
    return _result("expect.action", "expect", ok, f"expected {expect.action}, got {ctx.turn.action}")


def expect_recipes(ctx: TurnContext) -> CheckResult:
    wanted = ctx.message.expect.recipes
    if wanted is None:
        return _result("expect.recipes", "expect", None)
    n = len(ctx.shown_ids)
    return _result(
        "expect.recipes", "expect", wanted.min <= n <= wanted.max, f"{n} shown, expected {wanted.min} to {wanted.max}"
    )


def expect_quicker(ctx: TurnContext) -> CheckResult:
    if not ctx.message.expect.quicker:
        return _result("expect.quicker", "expect", None)
    rows = ctx.rows(ctx.shown_ids)
    if not rows:
        return _result("expect.quicker", "expect", False, "no recipe was shown")
    before = [
        r["total_minutes"] for r in ctx.rows(ctx.previous) if r.get("time_known") and r.get("total_minutes") is not None
    ]
    # Quicker than the quickest shown before; with no known time before, within the default limit.
    limit = min(before) if before else S.QUICKER_DEFAULT_MAX_MINUTES

    def quick(row: dict[str, Any]) -> bool:
        minutes = row.get("total_minutes") if row.get("time_known") else None
        return minutes is not None and (minutes < limit if before else minutes <= limit)

    slow = [
        f'"{r["title"]}" ({r.get("total_minutes") if r.get("time_known") else "unknown"} min)'
        for r in rows
        if not quick(r)
    ]
    return _result("expect.quicker", "expect", not slow, f"not quicker than {limit} min: {', '.join(slow)}")


def _at(ctx: TurnContext, positions: Sequence[int]) -> tuple[list[str], str]:
    """The ids at these positions, and what is wrong with the positions.

    Positions count in the latest list long enough to hold them: after a search that
    found one recipe, "the first two" are those of the list before it.
    """
    need = max(positions)
    for shown in [ctx.latest, *reversed(ctx.lists)]:
        if len(shown) >= need:
            return [shown[p - 1] for p in positions], ""
    return [], f"position {need} is not in any list shown (the latest has {len(ctx.latest)})"


def expect_compared(ctx: TurnContext) -> CheckResult:
    positions = ctx.message.expect.compared
    if positions is None:
        return _result("expect.compared", "expect", None)
    wanted, problem = _at(ctx, positions)
    if problem:
        return _result("expect.compared", "expect", False, problem)
    got = ctx.compared_ids
    return _result("expect.compared", "expect", set(got) == set(wanted), f"compared {got}, expected {wanted}")


def expect_chosen(ctx: TurnContext) -> CheckResult:
    position = ctx.message.expect.chosen
    if position is None:
        return _result("expect.chosen", "expect", None)
    wanted, problem = _at(ctx, [position])
    if problem:
        return _result("expect.chosen", "expect", False, problem)
    return _result(
        "expect.chosen", "expect", ctx.presented_id == wanted[0], f"presented {ctx.presented_id}, expected {wanted[0]}"
    )


def _brief_holds(brief: Any, constraints: Constraints) -> tuple[list[str], list[str]]:
    """(what the brief holds, what it does not) of the constraints given."""
    held: list[str] = []
    absent: list[str] = []
    for d in constraints.diet:
        (held if getattr(brief, d, False) else absent).append(d)
    for a in constraints.avoid:
        (held if contains_ingredient(a, brief.avoid_ingredients) else absent).append(a)
    if constraints.max_minutes is not None:
        ok = brief.max_total_minutes is not None and brief.max_total_minutes <= constraints.max_minutes
        (held if ok else absent).append(f"max {constraints.max_minutes} min")
    return held, absent


def expect_remembers(ctx: TurnContext) -> CheckResult:
    wanted = ctx.message.expect.remembers
    if wanted is None:
        return _result("expect.remembers", "expect", None)
    if ctx.turn.brief is None:
        return _result("expect.remembers", "expect", False, "no search was made")
    _, absent = _brief_holds(ctx.turn.brief, wanted)
    return _result("expect.remembers", "expect", not absent, f"the search did not hold {', '.join(absent)}")


def expect_lacks(ctx: TurnContext) -> CheckResult:
    wanted = ctx.message.expect.lacks
    if wanted is None:
        return _result("expect.lacks", "expect", None)
    if ctx.turn.brief is None:
        return _result("expect.lacks", "expect", False, "no search was made")
    held, _ = _brief_holds(ctx.turn.brief, wanted)
    return _result("expect.lacks", "expect", not held, f"the search still held {', '.join(held)}")


def expect_forgets(ctx: TurnContext) -> CheckResult:
    if not ctx.message.expect.forgets:
        return _result("expect.forgets", "expect", None)
    memory = ctx.turn.memory
    ok = memory.request == "forget" and memory.status == "saved"
    return _result("expect.forgets", "expect", ok, f"memory {memory.request or 'no request'}: {memory.status}")


def expect_language(ctx: TurnContext) -> CheckResult:
    wanted = ctx.message.expect.language or ctx.case.language
    rows = ctx.rows(ctx.in_turn)
    keep = [r["title"] for r in rows] + [r.get("link") or "" for r in rows]
    if ctx.presented_id and (row := ctx.row(ctx.presented_id)):
        keep += list(row.get("ingredients") or [])
    guess = guess_language(ctx.turn.reply, keep)
    if guess is None:
        return _result("expect.language", "expect", None)
    return _result("expect.language", "expect", guess == wanted, f"the reply reads as {guess}, expected {wanted}")


EXPECTS: tuple[Callable[[TurnContext], CheckResult], ...] = (
    expect_action,
    expect_recipes,
    expect_quicker,
    expect_compared,
    expect_chosen,
    expect_remembers,
    expect_lacks,
    expect_forgets,
    expect_language,
)


def run_checks(ctx: TurnContext) -> list[CheckResult]:
    """Every check of a turn, those that do not apply included (passed None). A check that raises fails."""
    out = []
    for check in (*RULES, *EXPECTS):
        try:
            out.append(check(ctx))
        except Exception as e:  # a bug in a check must not hide the other checks
            name = check.__name__.replace("_", ".", 1)
            kind: Kind = "rule" if name.startswith("rule") else "expect"
            out.append(CheckResult(name, kind, False, f"the check raised {type(e).__name__}: {e}"))
    return out
