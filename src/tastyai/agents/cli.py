"""Hold a conversation in the terminal: `tastyai-chat` (design D15).

When the person chooses a recipe, the command also says where the image of the
dish is (add-recipe-image D12). `--no-images` runs without images, `--open-images`
opens each image with the viewer of the system.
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
from pathlib import Path

import httpx

from tastyai.agents import render
from tastyai.agents.image import Illustrator
from tastyai.agents.llm import ConfigError, Models, api_key, load_env, make_models
from tastyai.agents.orchestrator import SEARCHING, Conversation, Illustrate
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
# The lines about the image. Like the other lines the command prints itself, they stay in English.
GENERATING_LINE = "Generating an image of the dish..."
IMAGE_LINE = "Image of the dish: {path}"
NO_IMAGE_LINE = "No image could be generated for this recipe."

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


async def chat(
    paths: Paths,
    models: Models,
    read: Callable[[str], str],
    write: Callable[[str], None],
    log_file: Path | None = None,
    illustrator: Illustrate | None = None,
    open_file: Callable[[str], None] | None = None,
) -> None:
    """Start the recipe tools, talk until the person leaves, then stop the tools.

    Without an `illustrator` the conversation has no images. With `open_file`, each
    image that was made is opened with it.
    """
    write(STARTING)
    async with open_recipe_tools(paths, log_file=log_file) as tools:
        agent = await SearchAgent.create(models.search, tools)
        conversation = Conversation(
            models.orchestrator,
            agent.run,
            tools,
            translator=models.translator,
            illustrator=illustrator,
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
            if turn.image is None:
                continue
            if turn.image.path:
                write(IMAGE_LINE.format(path=turn.image.path))
                if open_file:
                    open_file(turn.image.path)
            else:
                write(NO_IMAGE_LINE)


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
) -> None:
    """Run the command. `models`, `illustrator` and `open_file` are for tests.

    The image function is made here together with the models. A caller that gives
    its own models gets images only when it also gives an image function, so that a
    test never reaches the real image service by accident.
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
            illustrator = illustrator or make_illustrator(paths, write)
        except ConfigError as e:
            print(e, file=sys.stderr)
            sys.exit(EXIT_NOT_READY)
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
            chat(paths, models, read, write, log_file, illustrator, open_file if args.open_images else None)
        )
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
