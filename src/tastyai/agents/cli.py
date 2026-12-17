"""Hold a conversation in the terminal: `tastyai-chat` (design D15)."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from tastyai.agents import render
from tastyai.agents.llm import ConfigError, Models, load_env, make_models
from tastyai.agents.orchestrator import SEARCHING, Conversation
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tools import ToolsUnavailable, open_recipe_tools
from tastyai.data.settings import Paths
from tastyai.recipes_mcp.__main__ import missing_index_message

EXIT_NOT_READY = 2  # the API key or the search index is missing
EXIT_NO_TOOLS = 3  # the recipes MCP server could not be started
END_WORDS = {"exit", "quit"}
STARTING = "Starting the recipe tools (about 10 seconds)..."
SEARCHING_LINE = "Searching recipes..."
HOW_TO_END = 'Type "exit" to end.'


async def chat(
    paths: Paths,
    models: Models,
    read: Callable[[str], str],
    write: Callable[[str], None],
    log_file: Path | None = None,
) -> None:
    """Start the recipe tools, talk until the person leaves, then stop the tools."""
    write(STARTING)
    async with open_recipe_tools(paths, log_file=log_file) as tools:
        agent = await SearchAgent.create(models.search, tools)
        conversation = Conversation(
            models.orchestrator,
            agent.run,
            tools,
            translator=models.translator,
            on_event=lambda event: write(SEARCHING_LINE) if event == SEARCHING else None,
        )
        write(f"\n{render.GREETING}\n{HOW_TO_END}")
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
            write(f"\ntastyai> {turn.reply}")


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
) -> None:
    parser = argparse.ArgumentParser(
        prog="tastyai-chat", description="Talk to the TastyAI meal assistant in the terminal"
    )
    parser.add_argument("--data-dir", type=Path, default=None, help="data folder (default: ./data)")
    parser.add_argument(
        "--verbose", action="store_true", help="show model calls with their tokens, and the recipe tools' log"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    load_env()
    paths = Paths(args.data_dir) if args.data_dir else Paths()

    if models is None:
        try:
            models = make_models()
        except ConfigError as e:
            print(e, file=sys.stderr)
            sys.exit(EXIT_NOT_READY)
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
        asyncio.run(chat(paths, models, read, write, log_file))
    except ToolsUnavailable as e:
        print(e, file=sys.stderr)
        if log_file and (tail := _tail(log_file)):
            print(tail, file=sys.stderr)
        sys.exit(EXIT_NO_TOOLS)
    except KeyboardInterrupt:
        pass
    finally:
        if log_file:
            log_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
