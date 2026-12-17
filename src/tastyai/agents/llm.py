"""OpenRouter model setup and the one place every model call goes through (design D11, D13, D14)."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")


class ConfigError(RuntimeError):
    """The environment is not set up to call the models."""


class ModelCallError(RuntimeError):
    """A model call failed, also after its retry."""


class BudgetExceeded(RuntimeError):
    """The turn has used all the model calls it is allowed."""


class StructuredOutputError(RuntimeError):
    """The model's structured output did not match its record."""


def load_env(path: Path | None = None) -> None:
    """Read a `.env` file (by default the one in the current folder). Existing variables win."""
    from dotenv import load_dotenv

    load_dotenv(path or Path.cwd() / ".env", override=False)


def api_key() -> str:
    key = os.environ.get(S.API_KEY_VAR, "").strip()
    if not key:
        raise ConfigError(
            f"{S.API_KEY_VAR} is not set. Put your OpenRouter API key in a .env file in the project "
            f"folder (copy .env.example) or in the environment, then start again."
        )
    return key


def model_names() -> tuple[str, str]:
    """(orchestrator model, search agent model), from the environment or the defaults."""
    return (
        os.environ.get(S.ORCHESTRATOR_MODEL_VAR, "").strip() or S.DEFAULT_ORCHESTRATOR_MODEL,
        os.environ.get(S.SEARCH_MODEL_VAR, "").strip() or S.DEFAULT_SEARCH_MODEL,
    )


def translation_model_name() -> str:
    """The model that translates replies: its own setting, or the orchestrator's model (add-language-detection D8)."""
    return os.environ.get(S.TRANSLATION_MODEL_VAR, "").strip() or model_names()[0]


@dataclass
class Models:
    orchestrator: BaseChatModel
    search: BaseChatModel
    translator: BaseChatModel | None = None  # None: the orchestrator's model translates


def make_models() -> Models:
    """Create the models. Raises ConfigError, before any call, when the key is missing."""
    from langchain_openai import ChatOpenAI

    key = api_key()
    orchestrator, search = model_names()

    def create(name: str, max_tokens: int) -> BaseChatModel:
        return ChatOpenAI(
            model=name,
            base_url=S.OPENROUTER_BASE_URL,
            api_key=key,
            temperature=S.MODEL_TEMPERATURE,
            max_tokens=max_tokens,
            timeout=S.MODEL_TIMEOUT_S,
            max_retries=0,  # retries are ours, so that every attempt is counted (D13)
            extra_body={"reasoning": {"enabled": S.MODEL_REASONING_ENABLED}},  # an OpenRouter option
        )

    return Models(
        orchestrator=create(orchestrator, S.ORCHESTRATOR_MAX_OUTPUT_TOKENS),
        search=create(search, S.SEARCH_AGENT_MAX_OUTPUT_TOKENS),
        translator=create(translation_model_name(), S.TRANSLATION_MAX_OUTPUT_TOKENS),
    )


@dataclass
class CallCounter:
    """Counts model calls against a limit. Every attempt counts, retries included."""

    limit: int | None = None
    used: int = 0

    def take(self) -> None:
        if self.limit is not None and self.used >= self.limit:
            raise BudgetExceeded(f"model call limit of {self.limit} reached")
        self.used += 1


def _log_usage(label: str, response: AIMessage, seconds: float) -> None:
    usage = response.usage_metadata or {}
    name = (response.response_metadata or {}).get("model_name") or "unknown"
    log.info(
        "model call %s: model=%s input_tokens=%s output_tokens=%s seconds=%.1f",
        label,
        name,
        usage.get("input_tokens", "?"),
        usage.get("output_tokens", "?"),
        seconds,
    )


async def call_model(
    model: Any, messages: list[BaseMessage], *, label: str, counter: CallCounter | None = None, retries: int = 1
) -> AIMessage:
    """Call a model, logging its tokens. A failed call is retried once (D13)."""
    error: Exception | None = None
    for _ in range(retries + 1):
        if counter is not None:
            counter.take()
        started = time.perf_counter()
        try:
            response = await model.ainvoke(messages)
        except Exception as e:  # network error, timeout, rate limit, provider error
            log.warning("model call %s failed: %s", label, e)
            error = e
            continue
        _log_usage(label, response, time.perf_counter() - started)
        return response
    raise ModelCallError(f"The model call {label} failed: {error}") from error


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Replace `$ref` pointers with the definitions they point to, for providers that do not follow them."""
    definitions = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                target = definitions[node["$ref"].split("/")[-1]]
                rest = {k: v for k, v in node.items() if k != "$ref"}
                return resolve({**target, **rest})
            return {k: resolve(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


def record_tool(record: type[BaseModel], name: str, description: str) -> dict[str, Any]:
    """A tool definition whose inputs are the fields of a record: how structured output is asked for."""
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": _inline_refs(record.model_json_schema())},
    }


def bind_record(model: Any, record: type[BaseModel], name: str, description: str) -> Any:
    """The model, made to answer by filling in a record."""
    return model.bind_tools([record_tool(record, name, description)], tool_choice=name)


async def call_structured[T: BaseModel](
    bound_model: Any,
    messages: list[BaseMessage],
    record: type[T],
    *,
    name: str,
    label: str,
    counter: CallCounter | None = None,
    attempts: int = 2,
) -> T:
    """Ask for a record. Output that does not match is sent back once with the reason (D13)."""
    extra: list[BaseMessage] = []
    problem = "no output"
    for _ in range(attempts):
        response = await call_model(bound_model, [*messages, *extra], label=label, counter=counter)
        call = next((c for c in response.tool_calls if c["name"] == name), None)
        if call is None:
            problem = f"the tool {name} was not called"
        else:
            try:
                return record.model_validate(call["args"])
            except ValidationError as e:
                problem = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        log.warning("structured output for %s was invalid: %s", label, problem)
        extra = [HumanMessage(f"Your last output was not valid ({problem}). Call the tool {name} again, corrected.")]
    raise StructuredOutputError(problem)
