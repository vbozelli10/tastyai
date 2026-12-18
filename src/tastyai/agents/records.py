"""Typed records shared by the two agents (design D4, D5, D6).

- `Preferences`: what the person has asked for, kept in the conversation state.
- `SearchBrief`: what the orchestrator hands to the search agent.
- `SearchResult`: what the search agent hands back.
- `ConversationState`: everything the orchestrator remembers for one session.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator

from tastyai.data import settings as S

LIMIT_NAMES = ("max_total_minutes", "max_carbs_g", "max_kcal")
LIMIT_FIELDS = {"max_total_minutes": "total_minutes", "max_carbs_g": "carbs_g", "max_kcal": "kcal"}
DIET_FLAGS = ("low_carb", "vegetarian", "dairy_free")


def _clean_words(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values or []:
        word = " ".join(str(value).lower().split())
        if word and word not in seen:
            seen.append(word)
    return seen


class _Limits(BaseModel):
    """Limits and diet restrictions: the part that preferences and a brief share."""

    model_config = ConfigDict(extra="ignore")

    max_total_minutes: int | None = Field(
        default=None, gt=0, description="Maximum total time in minutes. Empty for no limit."
    )
    max_carbs_g: float | None = Field(
        default=None, gt=0, description="Maximum carbohydrates per serving, in grams. Empty for no limit."
    )
    max_kcal: float | None = Field(
        default=None, gt=0, description="Maximum calories per serving, in kcal. Empty for no limit."
    )
    low_carb: bool = Field(default=False, description="True when only low-carb recipes are wanted.")
    vegetarian: bool = Field(default=False, description="True when only vegetarian recipes are wanted.")
    dairy_free: bool = Field(default=False, description="True when only dairy-free recipes are wanted.")
    avoid_ingredients: list[str] = Field(
        default_factory=list, description='Ingredients the person does not want, one word or phrase each ("mushrooms").'
    )

    @field_validator("avoid_ingredients", mode="before")
    @classmethod
    def _normalize(cls, value: Any) -> list[str]:
        return _clean_words(value)


class Preferences(_Limits):
    """What the person has stated so far."""

    description: str = Field(
        default="",
        description='What the person wants, in a few words, with the cuisine and meal when given ("Italian dinner").',
    )


class SearchBrief(_Limits):
    """A self-contained request for the search agent. It never holds the conversation."""

    description: str = Field(min_length=1, description="What the person wants, in a few words.")
    exclude_ids: list[str] = Field(default_factory=list, description="Recipe ids to leave out (already shown).")
    wanted: int = Field(
        default=S.DEFAULT_RECIPES_WANTED,
        ge=S.MIN_RECIPES_WANTED,
        le=S.MAX_RECIPES_WANTED,
        description="How many recipes to recommend.",
    )


class RecipeFacts(BaseModel):
    """The values of a recipe that replies may state. Always copied from a tool result."""

    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    time_known: bool
    total_minutes: int | None = None  # empty when the time is unknown
    servings: int
    nutrition_known: bool
    kcal: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    low_carb: bool
    vegetarian: bool
    dairy_free: bool


class RecommendedRecipe(RecipeFacts):
    reason: str = Field(description="One sentence on why it fits the brief.")


class LoosenedLimit(BaseModel):
    limit: Literal["max_total_minutes", "max_carbs_g", "max_kcal"]
    asked: float = Field(description="The value the brief asked for.")
    used: float = Field(description="The highest value among the recipes returned.")


Outcome = Literal["found", "found_loosened", "nothing_found", "failed"]


class SearchResult(BaseModel):
    outcome: Outcome
    recipes: list[RecommendedRecipe] = Field(default_factory=list, description="In order of preference.")
    loosened: list[LoosenedLimit] = Field(default_factory=list)
    steps: int = Field(default=0, description="Model decisions taken during the run.")
    tool_calls: int = Field(default=0, description="Recipe tool calls made during the run.")
    detail: str = Field(default="", description="Why the search failed, when it did.")


Action = Literal["answer", "ask", "search", "present", "compare", "memory", "decline"]
# What a message about the memory asks for (add-session-memory, design D12).
MemoryRequest = Literal["", "show", "forget"]
# What a comparison question can be about (add-recipe-comparison, design D2).
Aspect = Literal[
    "time", "prep_time", "servings", "calories", "protein", "carbs", "fat",
    "low_carb", "vegetarian", "dairy_free", "all", "other",
]  # fmt: skip


class Understanding(BaseModel):
    """What the orchestrator's first model call returns for one message (design D3)."""

    model_config = ConfigDict(extra="ignore")

    action: Action = Field(
        description=(
            "answer: reply directly. ask: ask one clarifying question. search: look for recipes. "
            "present: the person chose one of the recipes shown. compare: a question about recipes "
            "already shown. memory: a message about what is remembered of the person. "
            "decline: the request is not about food."
        )
    )
    preferences: Preferences = Field(description="The complete, updated preferences after this message.")
    chosen_id: str | None = Field(
        default=None,
        description="For the action present: the id of the recipe the person chose, shown or chosen earlier.",
    )
    reply: str = Field(
        default="",
        description=(
            "For answer, ask and decline: the full reply to the person. Empty for search, present, compare and memory."
        ),
    )
    memory_request: MemoryRequest = Field(
        default="",
        description="For the action memory: show or forget. Empty for every other action.",
    )
    compare_ids: list[str] = Field(
        default_factory=list,
        description=(
            "For the action compare: the ids of the recipes the question is about, from the recipes shown. "
            "Empty when it is not clear which recipes are meant."
        ),
    )
    aspect: Aspect = Field(
        default="all",
        description=(
            "For the action compare: what the question is about. all when no aspect is named; "
            "other for anything the list does not have."
        ),
    )
    other_aspect: str = Field(
        default="", description='For the aspect other: the thing asked about, in one or two words ("taste").'
    )
    recipes_wanted: int | None = Field(
        default=None,
        description=(
            'For the action search: the number of recipes the person asks to see in this message ("show me five" '
            "is 5). Empty when the message names no number of recipes."
        ),
    )
    language: str = Field(
        default="",
        description=(
            "The language the person's latest message is written in, as a two-letter ISO 639-1 code in "
            'lowercase ("en", "es", "pt"). Empty when the message shows no language: a number, "ok", '
            "or only the name of a dish or the title of a recipe."
        ),
    )

    @field_validator("recipes_wanted", mode="before")
    @classmethod
    def _a_count(cls, value: Any) -> int | None:
        """A whole number, or none: a model that writes "five" or null asked for no number code can use."""
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
        return None

    @field_validator("language", "memory_request", mode="before")
    @classmethod
    def _no_language(cls, value: Any) -> str:
        """A model that leaves the field out writes null: that is "no language", not an invalid record."""
        return value if isinstance(value, str) else ""


class ReplyText(BaseModel):
    """The sentences the model writes around a list of suggestions (design D10)."""

    model_config = ConfigDict(extra="ignore")

    opening: str = Field(description="One short, friendly sentence before the list. No recipe names, no numbers.")
    closing: str = Field(description="One short question after the list, inviting the person to pick one or refine.")


class ConversationState(TypedDict, total=False):
    """The orchestrator's state. Plain values only, so that it can be saved and restored."""

    # Kept for the whole session
    messages: Annotated[list[dict[str, str]], operator.add]  # {"role": "user" | "assistant", "content": ...}
    preferences: dict[str, Any]
    shown: list[dict[str, Any]]  # every recipe suggested so far, in the order shown
    last_suggested: list[str]  # ids of the most recent list of suggestions, in order
    chosen_id: str | None
    language: str  # the conversation language, as a code ("en", "es"); add-language-detection D2
    # Reset at the start of each turn
    user_message: str
    action: str
    reply: str
    pending_choice: str | None  # the id the person chose this turn, before it is loaded
    compare_ids: list[str]  # what the model said a comparison question is about, before it is checked
    aspect: str
    other_aspect: str
    compared: list[str]  # the ids whose values the reply gives
    brief: dict[str, Any] | None
    result: dict[str, Any] | None
    model_calls: int
    search_runs: int
    # Language (add-language-detection, design D5, D10)
    reply_by_code: bool  # code wrote the reply, so it is in English and may need translating
    keep: list[str]  # recipe titles and links a translation must keep word for word
    written: list[str]  # the sentences of the reply the model wrote: they may be in the language already
    english_reply: str  # the reply as code wrote it, before any translation
    translated: bool  # the reply sent is a translation
    translation_calls: int
    english_lines: int  # lines of a translated reply sent in English (fix-evaluation-findings D1)
    recipes_asked: int | None  # reset each turn: the number of recipes the message asked for (fix D5)
    # The image of a chosen recipe (add-recipe-image, design D2, D10)
    presented: dict[str, Any] | None  # the record `present` wrote out this turn, for the image step
    image: dict[str, Any] | None  # the image result of this turn; None when no image was asked for
    # Memory across sessions (add-session-memory, design D6, D7, D15). Absent in a conversation without memory.
    session_id: str
    remembered: dict[str, Any]  # what the memory file holds for the person: read at the start, updated by each save
    memory_saved: dict[str, Any]  # the values last saved, to tell whether a turn has something new to save
    session_active: bool  # a search was made or a recipe chosen: the session gets its record
    memory_request: str  # reset each turn: what a message about the memory asked for
    memory: dict[str, Any] | None  # reset each turn: what happened to the memory


def new_state() -> dict[str, Any]:
    """The state of a session that has not started."""
    return {
        "messages": [],
        "preferences": Preferences().model_dump(),
        "shown": [],
        "last_suggested": [],
        "chosen_id": None,
        "language": S.DEFAULT_LANGUAGE,
    }


def recipes_wanted(asked: int | None) -> int:
    """How many recipes a search wants: the number asked for, kept between 1 and 5, or 3 (fix-evaluation-findings D5)."""
    if asked is None or asked < S.MIN_RECIPES_WANTED:
        return S.DEFAULT_RECIPES_WANTED
    return min(asked, S.MAX_RECIPES_WANTED)


def build_brief(
    preferences: Preferences,
    shown: list[dict[str, Any]],
    fallback_description: str = "",
    asked: int | None = None,
) -> SearchBrief:
    """The brief for a search: every stated preference plus the recipes already shown (design D6).

    `asked` is the number of recipes the message asked for, if any: it lasts for this search only.
    """
    description = preferences.description.strip() or fallback_description.strip() or "a meal"
    return SearchBrief(
        description=description,
        max_total_minutes=preferences.max_total_minutes,
        max_carbs_g=preferences.max_carbs_g,
        max_kcal=preferences.max_kcal,
        low_carb=preferences.low_carb,
        vegetarian=preferences.vegetarian,
        dairy_free=preferences.dairy_free,
        avoid_ingredients=list(preferences.avoid_ingredients),
        exclude_ids=[r["id"] for r in shown],
        wanted=recipes_wanted(asked),
    )
