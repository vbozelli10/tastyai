"""The conversation language, the translation of a reply and the check on it (add-language-detection).

- `conversation_language`: the rule that keeps or replaces the language of a session (design D2).
- `problems`: what a translation changed that it must not change (design D7).
- `translate`: one reply into the conversation language (design D6, D8), with a few lines left in
  English when only those fail (fix-evaluation-findings D1), or the English reply when the
  translation cannot be trusted.

Nothing here knows about recipes: it gets text, a language code and the words to keep.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from tastyai.agents import prompts
from tastyai.agents.llm import BudgetExceeded, CallCounter, ModelCallError, call_model
from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

_CODE = re.compile(r"[a-z]{2,3}")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_WORD = re.compile(r"[^\W\d_]{2,}")  # letters only, two or more


def language_code(value: Any) -> str:
    """A language code as the state keeps it ("es"), or "" when the value is not one.

    "ES" and "pt-BR" are accepted and become "es" and "pt"; "Spanish" is not a code.
    """
    if not isinstance(value, str):
        return ""
    code = re.split(r"[-_]", value.strip().lower())[0]
    return code if _CODE.fullmatch(code) else ""


def conversation_language(current: str | None, detected: Any) -> str:
    """The language after a message: the one it shows, or the one the conversation already had (D2)."""
    return language_code(detected) or language_code(current) or S.DEFAULT_LANGUAGE


# ---------------------------------------------------------------- the check (D7)


def lines(text: str) -> list[str]:
    """The lines of a reply that are not empty."""
    return [line.strip() for line in text.splitlines() if line.strip()]


def numbers(line: str) -> list[str]:
    """The numbers of a line, sorted. A decimal comma counts as a decimal point: "13,3" is "13.3"."""
    return sorted(found.replace(",", ".") for found in _NUMBER.findall(line))


def own_words(line: str, keep: Sequence[str] = ()) -> list[str]:
    """The words of a line that a translation would change: not the titles and links to keep, not the numbers."""
    for phrase in sorted(keep, key=len, reverse=True):
        if phrase:
            line = line.replace(phrase, " ")
    return _WORD.findall(line)


@dataclass(frozen=True)
class Problem:
    line: int | None  # position among the lines that are not empty, from 1; None for the text as a whole
    detail: str


def problems(
    source: str, translated: str, keep: Sequence[str] = (), written: Sequence[str] = ()
) -> list[Problem]:
    """What is wrong with a translation: lines, numbers or words to keep that changed, or a line left as it was.

    An empty list means the translation holds the same facts as the source, line by line,
    and no line of it is still the English one. `written` holds the sentences the model
    wrote: it may have written them in the person's language already, so they may stay.
    """
    source_lines, translated_lines = lines(source), lines(translated)
    if not translated_lines:
        return [Problem(None, "the translation is empty")]
    if len(source_lines) != len(translated_lines):
        return [
            Problem(
                None,
                f"the text has {len(source_lines)} lines and the translation has {len(translated_lines)}: "
                "keep every line, in the same order, and add none",
            )
        ]
    found: list[Problem] = []
    free = {line for sentence in written for line in lines(sentence)}
    for position, (before, after) in enumerate(zip(source_lines, translated_lines, strict=True), start=1):
        if Counter(numbers(before)) != Counter(numbers(after)):
            wanted = ", ".join(_NUMBER.findall(before)) or "none"
            found.append(Problem(position, f"the numbers must be exactly those of the text ({wanted})"))
        for phrase in keep:  # once per line is enough: a title inside a description may be translated (D3)
            if phrase and phrase in before and phrase not in after:
                found.append(Problem(position, f'"{phrase}" must stay exactly as written'))
        # A title alone, or "- Title: 42 min", is the same in every language; a sentence is not.
        if after == before and before not in free and len(own_words(before, keep)) >= S.UNTRANSLATED_MIN_WORDS:
            found.append(Problem(position, f'this line was left as it was, translate it: "{before}"'))
    return found


def describe(found: Sequence[Problem]) -> str:
    """The problems as one text, for the second try."""
    return "\n".join(
        f"- line {p.line}: {p.detail}" if p.line is not None else f"- {p.detail}" for p in found
    )


# ---------------------------------------------------------------- the translation (D6, D8)


@dataclass(frozen=True)
class Translation:
    text: str  # what to send: the translation, or the English reply
    translated: bool
    calls: int  # model calls made, failed ones included
    english_lines: int = 0  # lines of a translated reply sent in English, because they failed the check


def failing_lines(found: Sequence[Problem]) -> set[int] | None:
    """The positions of the lines that fail, or None when the translation fails as a whole."""
    if any(p.line is None for p in found):
        return None
    return {p.line for p in found if p.line is not None}


def in_part(source: str, translated: str, failing: set[int]) -> str:
    """The translation with each failing line replaced by its English line (fix-evaluation-findings D1).

    The lines are counted as `lines` counts them, so empty lines keep their place.
    """
    english = lines(source)
    out: list[str] = []
    position = 0
    for raw in translated.splitlines():
        if not raw.strip():
            out.append(raw)
            continue
        position += 1
        out.append(english[position - 1] if position in failing else raw)
    return "\n".join(out).strip()


def allowed_english(source: str) -> int:
    """How many lines of a translation may be sent in English (D1): a third of the lines, rounded down."""
    return int(len(lines(source)) * S.TRANSLATION_MAX_ENGLISH_SHARE)


def _text(response: AIMessage) -> str:
    content = response.content
    if isinstance(content, list):  # some providers answer in blocks
        content = "".join(block.get("text", "") if isinstance(block, dict) else str(block) for block in content)
    return str(content).strip()


def _cut_off(response: AIMessage) -> bool:
    return (response.response_metadata or {}).get("finish_reason") == "length"


def _request(text: str, language: str, keep: Sequence[str]) -> str:
    kept = "\n".join(f"- {phrase}" for phrase in keep if phrase) or "(none)"
    return (
        f"Language to translate into (ISO 639-1 code): {language}\n\n"
        f"Keep these exactly as written:\n{kept}\n\n"
        f"<text>\n{text}\n</text>"
    )


async def translate(
    model: Any, text: str, language: str, keep: Sequence[str] = (), written: Sequence[str] = ()
) -> Translation:
    """Translate a reply that code wrote. The English reply comes back when no translation can be trusted.

    At most `TRANSLATION_MAX_CALLS` model calls, every attempt counted: a translation that
    fails the check is asked for once more with the failing lines named, and a failed call
    is tried once more. When no attempt passes, the one that failed on the fewest lines is
    sent with those lines in English, if they are at most a third of its lines (D1).
    """
    if len(text) > S.TRANSLATION_MAX_SOURCE_CHARS:
        log.warning("reply of %d characters is too long to translate: sent in English", len(text))
        return Translation(text, False, 0)

    counter = CallCounter(limit=S.TRANSLATION_MAX_CALLS)
    messages: list[BaseMessage] = [
        SystemMessage(prompts.TRANSLATION_SYSTEM),
        HumanMessage(_request(text, language, keep)),
    ]
    extra: list[BaseMessage] = []
    best: tuple[str, set[int]] | None = None  # the attempt that failed on the fewest lines, the later on a tie (D1)
    while True:
        try:
            response = await call_model(
                model, [*messages, *extra], label="orchestrator-translate", counter=counter, retries=0
            )
        except BudgetExceeded:
            break
        except ModelCallError:
            continue  # counted; tried again while the turn has calls left
        candidate = _text(response)
        found = (
            [Problem(None, "the translation was cut off before its end: it must hold every line")]
            if _cut_off(response)
            else problems(text, candidate, keep, written)
        )
        if not found:
            return Translation(candidate, True, counter.used)
        failing = failing_lines(found)
        if failing is not None and (best is None or len(failing) <= len(best[1])):
            best = (candidate, failing)
        log.warning("translation into %s was not accepted:\n%s", language, describe(found))
        extra = [
            AIMessage(candidate),
            HumanMessage(prompts.TRANSLATION_RETRY.format(problems=describe(found))),
        ]
    if best is not None and len(best[1]) <= allowed_english(text):
        candidate, failing = best
        log.warning(
            "translation into %s sent with %d of %d lines in English", language, len(failing), len(lines(text))
        )
        return Translation(in_part(text, candidate, failing), True, counter.used, english_lines=len(failing))
    log.warning("no translation into %s passed the check: the reply is sent in English", language)
    return Translation(text, False, counter.used)
