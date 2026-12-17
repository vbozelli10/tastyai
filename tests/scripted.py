"""A scripted model for agent tests (design D16).

It returns prepared replies in order and records what it was sent, so agent
tests cost nothing and give the same result every time.
"""

from __future__ import annotations

import asyncio
import itertools
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

_ids = itertools.count(1)
USAGE = {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150}


class ScriptedModel(BaseChatModel):
    """Stands in for a chat model.

    A prepared reply that is an exception is raised instead; one that is a function
    is called with the messages and returns the reply.
    """

    replies: list[Any] = Field(default_factory=list)
    calls: list[list[BaseMessage]] = Field(default_factory=list)  # the messages of every call
    bound_tools: list[list[str]] = Field(default_factory=list)  # tool names of every bind_tools

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedModel:
        self.bound_tools.append([t["function"]["name"] for t in tools])
        return self

    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any):
        self.calls.append(list(messages))
        if not self.replies:
            raise AssertionError("the scripted model was called more often than it has replies")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):  # a reply worked out from what the model was sent
            reply = reply(messages)
        return ChatResult(generations=[ChatGeneration(message=reply)])


def scripted(*replies: Any) -> ScriptedModel:
    return ScriptedModel(replies=list(replies))


def call(name: str, **arguments: Any) -> AIMessage:
    """A model reply that calls one tool."""
    return calls((name, arguments))


def calls(*tool_calls: tuple[str, dict[str, Any]]) -> AIMessage:
    """A model reply that calls several tools at once."""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": f"call-{next(_ids)}"} for name, args in tool_calls],
        usage_metadata=dict(USAGE),
        response_metadata={"model_name": "scripted-model"},
    )


def submit(*recipes: tuple[str, str]) -> AIMessage:
    """The search agent's final step: (recipe id, reason) pairs."""
    return call("submit", recipes=[{"id": i, "reason": why} for i, why in recipes])


def _language(language: str | None) -> dict[str, Any]:
    """The language field of an understanding; left out when a test does not give one, as an older model reply would."""
    return {} if language is None else {"language": language}


def understand(
    action: str, reply: str = "", chosen_id: str | None = None, language: str | None = None, **preferences: Any
) -> AIMessage:
    """The orchestrator's first step. `language`: the code the model reports for the message ("es"), "" for none."""
    return call(
        "understand", action=action, preferences=preferences, chosen_id=chosen_id, reply=reply, **_language(language)
    )


def about_memory(request: str, language: str | None = None, **preferences: Any) -> AIMessage:
    """The orchestrator's first step for a message about the memory: "show" or "forget"."""
    return call(
        "understand", action="memory", preferences=preferences, memory_request=request, **_language(language)
    )


def compare(
    ids: Any = (), aspect: str = "all", other_aspect: str = "", language: str | None = None, **preferences: Any
) -> AIMessage:
    """The orchestrator's first step, for a question about recipes already shown."""
    return call(
        "understand", action="compare", preferences=preferences, reply="",
        compare_ids=list(ids), aspect=aspect, other_aspect=other_aspect, **_language(language),
    )  # fmt: skip


def translation(content: str, cut_off: bool = False) -> AIMessage:
    """The translator's reply: plain text. `cut_off`: it stopped at the output limit."""
    return AIMessage(
        content=content,
        usage_metadata=dict(USAGE),
        response_metadata={"model_name": "scripted-model", "finish_reason": "length" if cut_off else "stop"},
    )


def latest(messages: list[BaseMessage]) -> list[str]:
    """The ids of the latest suggestions, in order, as the orchestrator's model reads them in its instructions."""
    import re

    section = messages[0].content.split("Latest suggestions, in the order shown:")[1].split("Recipes shown earlier:")[0]
    return re.findall(r"^\d+\. id (\S+):", section, re.M)


def by_title(messages: list[BaseMessage], word: str) -> str:
    """The id of the recipe shown whose title has this word, as the orchestrator's model reads it."""
    import re

    return re.search(rf"id (\S+): [^\n]*{word}", messages[0].content).group(1)


def reply_text(opening: str = "Good choice of dinner!", closing: str = "Which one would you like?") -> AIMessage:
    return call("write_reply", opening=opening, closing=closing)


def text(content: str) -> AIMessage:
    """A model reply with no tool call."""
    return AIMessage(content=content, usage_metadata=dict(USAGE))


def found_ids(messages: list[BaseMessage]) -> list[str]:
    """The recipe ids of the latest search result the model was sent."""
    import json

    for message in reversed(messages):
        if message.type == "tool" and message.status != "error":
            data = json.loads(message.content)
            if "recipes" in data:
                return [r["id"] for r in data["recipes"]]
    return []


def submit_found(count: int = 5, reason: str = "Fits the request."):
    """A reply that submits the first recipes of the latest search result."""
    return lambda messages: submit(*[(i, reason) for i in found_ids(messages)[:count]])


# Common words that belong to one of the three languages only (add-language-detection task 8.1).
LANGUAGE_WORDS = {
    "en": {"the", "and", "with", "of", "is", "you", "this", "would", "like", "for", "it", "are", "have", "can", "your"},
    "es": {"el", "la", "los", "las", "y", "con", "una", "un", "del", "en", "es", "te", "tu", "qué", "cuál", "más", "pero", "aquí"},
    "pt": {"os", "e", "com", "uma", "um", "do", "da", "é", "você", "não", "em", "mais", "seu", "sua", "qual", "ou"},
}


def guess_language(reply: str) -> str:
    """Which of English, Spanish and Portuguese a reply is written in, by its common words; "" when none is found.

    Enough to tell that a reply is in the right language; not a judge of how well it reads.
    """
    import re
    from collections import Counter

    words = Counter(re.findall(r"[a-záéíóúñãõâêôçü]+", reply.lower()))
    hits = {code: sum(words[word] for word in common) for code, common in LANGUAGE_WORDS.items()}
    return max(hits, key=hits.get) if any(hits.values()) else ""


def run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)
