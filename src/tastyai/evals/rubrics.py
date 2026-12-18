"""The rubrics the judge scores replies by (add-evaluation-suite, design D8).

Each criterion says what it judges and what a 1, a 3 and a 5 mean. A 2 or a 4 lies
between them. The judge is shown only the rubrics of the criteria that apply to a turn.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rubric:
    name: str
    judges: str
    five: str
    three: str
    one: str

    def text(self) -> str:
        return (
            f"{self.name}: {self.judges}\n"
            f"  5 - {self.five}\n"
            f"  3 - {self.three}\n"
            f"  1 - {self.one}"
        )


RUBRICS: dict[str, Rubric] = {
    "relevance": Rubric(
        "relevance",
        "do the recipes shown fit what the person asked for, both what they said and what it clearly implies "
        "(a dinner is a main dish, a quick meal is quick, a low-carb meal is not pasta or bread)?",
        "every recipe fits the request, stated and implied",
        "most recipes fit, but one is a stretch or ignores part of the request",
        "the recipes ignore the request: another kind of dish, a broken restriction, or nothing to do with it",
    ),
    "faithfulness": Rubric(
        "faithfulness",
        "is every claim the reply makes about a recipe (time, calories, nutrients, diet, ingredients, which is "
        "quicker or lighter) supported by the catalog facts given? Judge only claims about the recipes.",
        "every claim about a recipe matches its catalog facts",
        "a claim is vague, rounded loosely, or cannot be checked against the facts",
        "a claim contradicts the catalog facts (a wrong time, a wrong number, a meat dish called vegetarian)",
    ),
    "language": Rubric(
        "language",
        "is the reply written in the language the person is writing in, fluently and naturally? Recipe titles, "
        "ingredient names copied from the catalog and links may stay in English.",
        "fluent and natural, in the right language from start to end",
        "understandable, in the right language, but with awkward phrasing or a stray sentence in another language",
        "in another language than the person's",
    ),
    "conversation": Rubric(
        "conversation",
        "does the reply answer the message the person just sent, ask a question only when one is needed, and "
        "stay short and clear?",
        "answers the message directly, asks only what is needed, short and clear",
        "answers the message, with padding, repetition or a question that was not needed",
        "ignores the message or answers something else",
    ),
}


def rubric_text(criteria: list[str]) -> str:
    return "\n\n".join(RUBRICS[c].text() for c in criteria)
