"""The judge: a second model that scores replies from 1 to 5 (add-evaluation-suite, design D8, D9, D10).

One call per turn scores every criterion that applies, each with its reason first. The
judge is shown the conversation, the reply and the catalog facts of the recipes in the
turn: never the assistant's prompts, never what the checks found.

Before its scores are trusted, the judge scores hand-written calibration examples; when
too few land in their band, its scores are reported and decide nothing.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field, create_model

from tastyai.agents.llm import ModelCallError, StructuredOutputError, api_key, bind_record, call_structured
from tastyai.data import settings as S
from tastyai.evals.cases import Constraints, Criterion
from tastyai.evals.checks import TurnContext
from tastyai.evals.rubrics import rubric_text

CALIBRATION_FILE = S.EVALS_DIR / "calibration.yaml"
TOOL_NAME = "record_judgement"
LABEL = "judge"

SYSTEM = """You judge the replies of TastyAI, a meal assistant that recommends recipes from a fixed catalog.

You are given what the conversation is about, what the person stated, the conversation so far,
the person's latest message, the assistant's reply to it, and the catalog facts of every recipe
the reply names. Judge that reply only, on the criteria below, from 1 to 5.

For each criterion, write your reason first, in one or two sentences that name what you saw,
then the score that follows from it. A 2 or a 4 lies between the anchors. Do not reward length.
Recipe titles, ingredient names and links stay as the catalog writes them, in English: that is
never a fault. Judge only the criteria asked for.

Criteria:
{rubrics}"""


class Score(BaseModel):
    """What the judge gives for one criterion: the reason first, then the score."""

    model_config = ConfigDict(extra="ignore")

    reason: str = Field(min_length=1, description="One or two sentences on what you saw, before the score.")
    score: int = Field(ge=1, le=5, description="1 to 5, following the rubric.")


def record_for(criteria: list[str]) -> type[BaseModel]:
    """The structured output for these criteria, each required."""
    fields: dict[str, Any] = {c: (Score, Field(description=f"Your judgement of {c}.")) for c in criteria}
    return create_model("Judgement", __config__=ConfigDict(extra="ignore"), **fields)


# ---------------------------------------------------------------------- what the judge is shown


@dataclass(frozen=True)
class JudgeInput:
    """Everything the judge is shown about one reply."""

    about: str
    stated: Constraints
    history: list[tuple[str, str]]  # earlier messages and replies of the session
    message: str
    reply: str
    recipes: list[dict[str, Any]]  # catalog facts of the recipes the reply names
    presented: dict[str, Any] | None = None  # the full catalog record of a presented recipe
    criteria: list[str] = field(default_factory=list)


def _cut(text: str, limit: int = S.JUDGE_EARLIER_TURN_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + " [...]"


def facts(row: dict[str, Any]) -> dict[str, Any]:
    """The catalog facts of a recipe the judge is shown."""
    known = bool(row.get("nutrition_known"))
    return {
        "title": row.get("title"),
        "total_minutes": row.get("total_minutes") if row.get("time_known") else "unknown",
        "kcal": row.get("kcal") if known else "unknown",
        "carbs_g": row.get("carbs_g") if known else "unknown",
        "protein_g": row.get("protein_g") if known else "unknown",
        "fat_g": row.get("fat_g") if known else "unknown",
        "low_carb": bool(row.get("low_carb")),
        "vegetarian": bool(row.get("vegetarian")),
        "dairy_free": bool(row.get("dairy_free")),
        "cuisine": row.get("cuisine"),
        "meal_type": row.get("meal_type"),
        "ingredients": list(row.get("ingredient_names") or []),
    }


def _stated(constraints: Constraints) -> str:
    parts = [d.replace("_", "-") for d in constraints.diet]
    parts += [f"no {a}" for a in constraints.avoid]
    if constraints.max_minutes is not None:
        parts.append(f"at most {constraints.max_minutes} minutes")
    return ", ".join(parts) or "nothing"


def messages_for(item: JudgeInput) -> list[Any]:
    """The system and human messages of one judgement."""
    earlier = "\n".join(f"Person: {_cut(say)}\nAssistant: {_cut(reply)}" for say, reply in item.history) or "(none)"
    shown = json.dumps([facts(r) for r in item.recipes], ensure_ascii=False, indent=1) if item.recipes else "(none)"
    parts = [
        f"What this conversation is about: {item.about}",
        f"What the person has stated: {_stated(item.stated)}",
        f"The conversation so far:\n{earlier}",
        f"The person's latest message:\n{item.message}",
        f"The assistant's reply to judge:\n{item.reply}",
        f"Catalog facts of the recipes the reply names:\n{shown}",
    ]
    if item.presented is not None:
        lines = {
            "title": item.presented.get("title"),
            "ingredients": list(item.presented.get("ingredients") or []),
            "directions": list(item.presented.get("directions") or []),
        }
        parts.append(f"The full catalog record of the recipe presented:\n{json.dumps(lines, ensure_ascii=False, indent=1)}")
    parts.append(f"Judge these criteria: {', '.join(item.criteria)}.")
    return [SystemMessage(SYSTEM.format(rubrics=rubric_text(item.criteria))), HumanMessage("\n\n".join(parts))]


# ---------------------------------------------------------------------- which criteria (D9)


def criteria_for(ctx: TurnContext) -> list[str]:
    """relevance when recipes are shown; faithfulness when the reply states facts about recipes; always language and conversation."""
    chosen = []
    if ctx.shown_ids:
        chosen.append("relevance")
    if ctx.shown_ids or ctx.compared_ids or ctx.presented_id:
        chosen.append("faithfulness")
    chosen += ["language", "conversation"]
    skip = set(ctx.message.skip_judge)
    return [c for c in chosen if c not in skip]


def input_for(ctx: TurnContext, history: list[tuple[str, str]]) -> JudgeInput:
    return JudgeInput(
        about=ctx.case.about,
        stated=ctx.constraints,
        history=history,
        message=ctx.message.say,
        reply=ctx.turn.reply,
        recipes=ctx.rows(ctx.in_turn),
        presented=ctx.row(ctx.presented_id) if ctx.presented_id else None,
        criteria=criteria_for(ctx),
    )


# ---------------------------------------------------------------------- judging


@dataclass(frozen=True)
class Judgement:
    scores: dict[str, Score | None]  # None: missing
    error: str = ""  # why the judgement is missing

    @property
    def missing(self) -> int:
        return sum(1 for s in self.scores.values() if s is None)


async def judge(model: Any, item: JudgeInput) -> Judgement:
    """Score one reply on its criteria. A judgement that fails after one retry is missing, never low."""
    if not item.criteria:
        return Judgement({})
    record = record_for(item.criteria)
    bound = bind_record(model, record, TOOL_NAME, "Record your judgement: for each criterion, the reason, then the score.")
    try:
        result = await call_structured(bound, messages_for(item), record, name=TOOL_NAME, label=LABEL)
    except (StructuredOutputError, ModelCallError) as e:
        return Judgement({c: None for c in item.criteria}, error=f"{type(e).__name__}: {e}"[:300])
    return Judgement({c: getattr(result, c) for c in item.criteria})


def judge_model_name() -> str:
    return os.environ.get(S.JUDGE_MODEL_VAR, "").strip() or S.DEFAULT_JUDGE_MODEL


def make_judge_model(name: str | None = None) -> Any:
    """The judge's model on OpenRouter. Raises ConfigError, before any call, when the key is missing."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=name or judge_model_name(),
        base_url=S.OPENROUTER_BASE_URL,
        api_key=api_key(),
        temperature=S.JUDGE_TEMPERATURE,
        max_tokens=S.JUDGE_MAX_OUTPUT_TOKENS,
        timeout=S.MODEL_TIMEOUT_S,
        max_retries=0,  # retries are ours, so that every attempt is counted
        extra_body={"reasoning": {"enabled": False}},
    )


def same_family(judge_name: str, assistant_name: str) -> bool:
    """Whether the judge's model comes from the assistant's provider ("anthropic/..." and "anthropic/...")."""
    return judge_name.split("/", 1)[0].lower() == assistant_name.split("/", 1)[0].lower()


# ---------------------------------------------------------------------- calibration (D10)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Exchange(_Strict):
    say: str
    reply: str


class Example(_Strict):
    """A hand-written reply, the criterion it tests, and the band its score must land in."""

    id: str
    criterion: Criterion
    band: tuple[int, int]
    about: str
    stated: Constraints = Field(default_factory=Constraints)
    history: tuple[Exchange, ...] = ()
    say: str
    reply: str
    recipes: tuple[dict[str, Any], ...] = ()
    judged: tuple[Criterion, ...] = ("relevance", "faithfulness", "language", "conversation")

    def as_input(self) -> JudgeInput:
        return JudgeInput(
            about=self.about,
            stated=self.stated,
            history=[(e.say, e.reply) for e in self.history],
            message=self.say,
            reply=self.reply,
            recipes=[dict(r) for r in self.recipes],
            criteria=list(self.judged),
        )


def load_calibration(path: Path = CALIBRATION_FILE) -> list[Example]:
    import yaml

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))  # `recipes` holds the anchors the examples use
    examples = [Example.model_validate(item) for item in raw["examples"]]
    for example in examples:
        if example.criterion not in example.judged:
            raise ValueError(f"calibration example {example.id}: its criterion is not judged")
        low, high = example.band
        if not 1 <= low <= high <= 5:
            raise ValueError(f"calibration example {example.id}: the band must be within 1 to 5")
    return examples


@dataclass(frozen=True)
class ExampleResult:
    example: str
    criterion: str
    band: tuple[int, int]
    score: int | None  # None: missing
    reason: str

    @property
    def in_band(self) -> bool:
        return self.score is not None and self.band[0] <= self.score <= self.band[1]


@dataclass(frozen=True)
class Calibration:
    results: list[ExampleResult]

    @property
    def in_band(self) -> int:
        return sum(r.in_band for r in self.results)

    @property
    def needed(self) -> int:
        """14 of 16, and the same share of another number of examples."""
        return math.ceil(len(self.results) * S.CALIBRATION_MIN_IN_BAND / S.CALIBRATION_EXAMPLES)

    @property
    def trusted(self) -> bool:
        return bool(self.results) and self.in_band >= self.needed

    def as_dict(self) -> dict[str, Any]:
        return {
            "in_band": self.in_band,
            "examples": len(self.results),
            "needed": self.needed,
            "trusted": self.trusted,
            "results": [
                {"example": r.example, "criterion": r.criterion, "band": list(r.band), "score": r.score,
                 "in_band": r.in_band, "reason": r.reason}
                for r in self.results
            ],
        }


async def calibrate(model: Any, examples: list[Example]) -> Calibration:
    """Judge every calibration example and see how many land in their band."""
    results = []
    for example in examples:
        judgement = await judge(model, example.as_input())
        score = judgement.scores.get(example.criterion)
        results.append(
            ExampleResult(
                example.id,
                example.criterion,
                example.band,
                score.score if score else None,
                score.reason if score else judgement.error,
            )
        )
    return Calibration(results)
