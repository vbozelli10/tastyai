"""Hold a conversation in the terminal: `tastyai-chat` (design D15).

When the person chooses a recipe, the command also says where the image of the
dish is (add-recipe-image D12). `--no-images` runs without images, `--open-images`
opens each image with the viewer of the system.

The command remembers a few things about the person between runs (add-session-memory
D16): `--user NAME` says who is talking, `--no-memory` runs without reading or
saving anything, and `--forget` deletes what is remembered for the person and stops.

Each turn is traced in LangFuse when its two keys are set (add-tracing D14):
`--no-tracing` switches that off, and `--metrics` prints what each turn used.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import httpx

from tastyai.agents import render, tracing
from tastyai.agents.image import Illustrator
from tastyai.agents.llm import ConfigError, Models, api_key, load_env, make_models
from tastyai.agents.memory import InvalidName, MemoryStore, clean_name
from tastyai.agents.orchestrator import SEARCHING, Conversation, Illustrate
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tools import ToolsUnavailable, open_recipe_tools
from tastyai.agents.tracing import Tracer, Usage
from tastyai.data import settings as S
from tastyai.data.settings import Paths
from tastyai.recipes_mcp.__main__ import missing_index_message

EXIT_NOT_READY = 2  # the API key or the search index is missing
EXIT_NO_TOOLS = 3  # the recipes MCP server could not be started
EXIT_MEMORY = 4  # the memory of a person could not be deleted
END_WORDS = {"exit", "quit"}
STARTING = "Starting the recipe tools (about 10 seconds)..."
SEARCHING_LINE = "Searching recipes..."
HOW_TO_END = 'Type "exit" to end.'
# The lines about the image. Like the other lines the command prints itself, they stay in English.
GENERATING_LINE = "Generating an image of the dish..."
IMAGE_LINE = "Image of the dish: {path}"
NO_IMAGE_LINE = "No image could be generated for this recipe."

# The lines about the memory, also in English: the command says them, not the assistant.
FORGOTTEN_LINE = 'Deleted everything that was remembered for "{user}".'
NOTHING_TO_FORGET_LINE = 'Nothing is remembered for "{user}".'
FORGET_FAILED_LINE = 'The memory of "{user}" could not be deleted ({reason}). The file was left as it is: {path}'

# The lines about tracing (add-tracing D14), also in English.
TRACING_LINE = "Tracing this session in LangFuse: session {session_id}"
TRACING_OFF_LINE = "Tracing is off: {why}"
QUIET_REASONS = {"no_keys", "switched_off", "not_set"}  # tracing was not asked for: nothing to say

log = logging.getLogger("tastyai.agents")


def make_illustrator(
    paths: Paths,
    write: Callable[[str], None],
    *,
    key: str | None = None,
    model: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Illustrator:
    """The image function of the command: images go to the data folder, and a line says when one is being made.

    `key` and `transport` are for tests, which give a stand-in for the image service.
    """
    return Illustrator(
        key or api_key(), paths.images, model, transport=transport, on_request=lambda: write(GENERATING_LINE)
    )


def open_with_viewer(path: str) -> None:
    """Open a file with the viewer of the system, without waiting for it."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log.warning("the image could not be opened: %s", e)


def forget(paths: Paths, user: str, write: Callable[[str], None]) -> bool:
    """Delete what is remembered for a person and say so. Needs no key, no index and no recipe tools.

    Returns False when the memory could not be deleted.
    """
    store = MemoryStore(paths.memory)
    if not paths.memory.exists():  # nothing to delete, and no reason to create the file
        write(NOTHING_TO_FORGET_LINE.format(user=user))
        return True
    before = store.read(user)
    result = store.forget(user)
    if result.status != "saved":
        write(FORGET_FAILED_LINE.format(user=user, reason=result.reason or "error", path=paths.memory))
        return False
    known = before.has_something or bool(before.language)
    write((FORGOTTEN_LINE if known else NOTHING_TO_FORGET_LINE).format(user=user))
    return True


def _count(number: int, one: str, many: str | None = None) -> str:
    return f"{number:,} {one if number == 1 else (many or one + 's')}"


def _cost(usd: float) -> str:
    if usd == 0:
        return "$0"
    return f"${usd:.4f}" if usd >= 0.0001 else f"${usd:.6f}"


def usage_line(usage: Usage, *, session: bool = False, english_lines: int = 0) -> str:
    """What a turn, or the whole session, used, in one line (add-tracing D14).

    `english_lines`: lines of a translated reply sent in English (fix-evaluation-findings D1).
    """
    parts = [_count(usage.turns, "turn")] if session else []
    parts += [
        f"{usage.seconds:.1f} s",
        _count(usage.model_calls, "model call"),
        f"{usage.input_tokens:,} input and {usage.output_tokens:,} output tokens",
        _cost(usage.cost_usd) if usage.cost_complete else f"at least {_cost(usage.cost_usd)}",
        _count(usage.tool_calls, "tool call"),
    ]
    if usage.image_requests:
        parts.append(_count(usage.image_requests, "image request"))
    if english_lines:
        parts.append(_count(english_lines, "line") + " left in English")
    return ("[session: " if session else "[") + " | ".join(parts) + "]"


def tracing_line(tracer: Tracer, session_id: str) -> str | None:
    """The line about tracing before the greeting: on, off with a reason, or none (add-tracing D14)."""
    if tracer.on:
        return TRACING_LINE.format(session_id=session_id)
    if tracer.reason in QUIET_REASONS:
        return None
    return TRACING_OFF_LINE.format(why=tracing.describe_reason(tracer.reason))


async def chat(
    paths: Paths,
    models: Models,
    read: Callable[[str], str],
    write: Callable[[str], None],
    log_file: Path | None = None,
    illustrator: Illustrate | None = None,
    open_file: Callable[[str], None] | None = None,
    memory: MemoryStore | None = None,
    user: str = S.MEMORY_DEFAULT_USER,
    tracer: Tracer | None = None,
    metrics: bool = False,
) -> None:
    """Start the recipe tools, talk until the person leaves, then stop the tools.

    Without an `illustrator` the conversation has no images. With `open_file`, each
    image that was made is opened with it. Without a `memory` nothing is read or
    saved between runs; with one, a returning `user` is welcomed with what is remembered.

    The keys of the tracing service are checked while the recipe tools start. With
    `metrics`, a line after each reply says what the turn used, and one at the end
    gives the totals of the session. Sending what is waiting is left to the caller.
    """
    tracer = tracer or Tracer()
    write(STARTING)
    checked = asyncio.create_task(asyncio.to_thread(tracer.check))  # at the same time as the tools start
    async with open_recipe_tools(paths, log_file=log_file) as tools:
        await checked
        agent = await SearchAgent.create(models.search, tools)
        conversation = Conversation(
            models.orchestrator,
            agent.run,
            tools,
            translator=models.translator,
            illustrator=illustrator,
            memory=memory,
            user=user,
            on_event=lambda event: write(SEARCHING_LINE) if event == SEARCHING else None,
            tracer=tracer,
        )
        if line := tracing_line(tracer, conversation.session_id):
            write(line)
        welcome = await conversation.start()  # the greeting, or what is remembered for a returning person
        write(f"\n{welcome.text}\n{HOW_TO_END}")
        total = replace(welcome.usage, turns=0)  # the start counts in the totals, not as a turn
        while True:
            try:
                text = (await asyncio.to_thread(read, "\nyou> ")).strip()
            except EOFError:
                break
            if text.lower() in END_WORDS:
                break
            if not text:
                continue
            turn = await conversation.send(text)
            total += turn.usage
            write(f"\ntastyai> {turn.reply}")
            if turn.image is not None:
                if turn.image.path:
                    write(IMAGE_LINE.format(path=turn.image.path))
                    if open_file:
                        open_file(turn.image.path)
                else:
                    write(NO_IMAGE_LINE)
            if metrics:
                write(usage_line(turn.usage, english_lines=turn.english_lines))
        if metrics:
            write(usage_line(total, session=True))


def _tail(path: Path, lines: int = 8) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").strip().splitlines()[-lines:])
    except OSError:
        return ""


def main(
    argv: list[str] | None = None,
    *,
    models: Models | None = None,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
    illustrator: Illustrate | None = None,
    open_file: Callable[[str], None] = open_with_viewer,
    tracer: Tracer | None = None,
) -> None:
    """Run the command. `models`, `illustrator`, `open_file` and `tracer` are for tests.

    The memory is on unless `--no-memory` is given: it is a file in the data folder.

    The image function is made here together with the models. A caller that gives
    its own models gets images only when it also gives an image function, so that a
    test never reaches the real image service by accident.

    Tracing follows the same rule (add-tracing D14): the command traces from the
    environment only when it makes its own models; a caller that gives models is
    traced only when it also gives a tracer. What is waiting is sent at the end,
    also after an interruption from the keyboard, for at most 10 seconds.
    """
    parser = argparse.ArgumentParser(
        prog="tastyai-chat", description="Talk to the TastyAI meal assistant in the terminal"
    )
    parser.add_argument("--data-dir", type=Path, default=None, help="data folder (default: ./data)")
    parser.add_argument(
        "--verbose", action="store_true", help="show model calls with their tokens, and the recipe tools' log"
    )
    parser.add_argument("--no-images", action="store_true", help="do not generate an image of the chosen recipe")
    parser.add_argument(
        "--open-images", action="store_true", help="open each generated image with the viewer of the system"
    )
    parser.add_argument(
        "--user",
        default=S.MEMORY_DEFAULT_USER,
        metavar="NAME",
        help=f"who is talking: what is remembered between runs is kept under this name (default: {S.MEMORY_DEFAULT_USER})",
    )
    parser.add_argument("--no-memory", action="store_true", help="remember nothing: read and save no memory")
    parser.add_argument(
        "--forget", action="store_true", help="delete what is remembered for --user and stop, without a conversation"
    )
    parser.add_argument("--no-tracing", action="store_true", help="do not send traces to LangFuse, even with its keys set")
    parser.add_argument(
        "--metrics", action="store_true", help="print the time, model calls, tokens and cost of each turn and of the session"
    )
    args = parser.parse_args(argv)
    try:
        user = clean_name(args.user)
    except InvalidName as e:
        parser.error(str(e))

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not args.verbose:  # the tracing packages log every failed send; the command says once that tracing is off
        for name in ("langfuse", "opentelemetry"):
            logging.getLogger(name).setLevel(logging.CRITICAL)
    load_env()
    paths = Paths(args.data_dir) if args.data_dir else Paths()

    if args.forget:  # before anything that needs a key, the index or the recipe tools
        if not forget(paths, user, write):
            sys.exit(EXIT_MEMORY)
        return
    memory = None if args.no_memory else MemoryStore(paths.memory)

    if models is None:
        try:
            models = make_models()
            illustrator = illustrator or make_illustrator(paths, write)
        except ConfigError as e:
            print(e, file=sys.stderr)
            sys.exit(EXIT_NOT_READY)
        tracer = tracer or tracing.from_environment(switched_off=args.no_tracing)
    if tracer is None or args.no_tracing:
        tracer = Tracer(reason="switched_off" if args.no_tracing else "not_set")
    if args.no_images:
        illustrator = None
    if not paths.qdrant.exists():
        print(missing_index_message(paths), file=sys.stderr)
        sys.exit(EXIT_NOT_READY)

    # The recipe tools' own log would clutter the conversation, so it goes to a file unless asked for.
    log_file = None
    if not args.verbose:
        handle, name = tempfile.mkstemp(prefix="tastyai-mcp-", suffix=".log")
        os.close(handle)
        log_file = Path(name)
    try:
        asyncio.run(
            chat(
                paths,
                models,
                read,
                write,
                log_file,
                illustrator,
                open_file if args.open_images else None,
                memory,
                user,
                tracer=tracer,
                metrics=args.metrics,
            )
        )
    except ToolsUnavailable as e:
        print(e, file=sys.stderr)
        if log_file and (tail := _tail(log_file)):
            print(tail, file=sys.stderr)
        sys.exit(EXIT_NO_TOOLS)
    except KeyboardInterrupt:
        pass
    finally:
        tracer.send()  # what is waiting, for at most 10 seconds; also after an interruption
        if log_file:
            log_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
