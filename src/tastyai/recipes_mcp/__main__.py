"""Start the recipes MCP server over stdio: `tastyai-mcp` (design D2, D3).

Standard output belongs to the protocol, so everything else goes to standard
error. The model and the index are loaded before the server accepts calls.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from tastyai.data import settings as S
from tastyai.data.settings import Paths

log = logging.getLogger("tastyai.recipes_mcp")

BUILD_COMMAND = "tastyai-data run all"
EXIT_NO_INDEX = 2
EXIT_CANNOT_OPEN = 3


def missing_index_message(paths: Paths) -> str:
    return f"The search index was not found at {paths.qdrant}. Build it first with: {BUILD_COMMAND}"


def open_search(paths: Paths):
    """Open the index, load the embedding model and run a warm-up query.

    Raises FileNotFoundError when the index has not been built.
    """
    from tastyai.data.search import RecipeSearch

    if not paths.qdrant.exists():
        raise FileNotFoundError(missing_index_message(paths))
    search = RecipeSearch(paths)
    if not search.client.collection_exists(S.COLLECTION_NAME):
        search.close()
        raise FileNotFoundError(missing_index_message(paths))
    search.search("warm-up", limit=1)  # loads the model, so the first real search is not the slow one
    return search


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="tastyai-mcp",
        description="TastyAI recipes MCP server (stdio): search_recipes, get_recipe, compare_recipes",
    )
    parser.add_argument("--data-dir", type=Path, default=None, help="data folder (default: ./data)")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    paths = Paths(args.data_dir) if args.data_dir else Paths()
    started = time.time()
    try:
        search = open_search(paths)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        sys.exit(EXIT_NO_INDEX)
    except Exception as e:  # for example the index is open in another process
        print(f"The search index at {paths.qdrant} could not be opened: {e}", file=sys.stderr)
        sys.exit(EXIT_CANNOT_OPEN)
    log.info("recipes MCP server ready in %.1fs", time.time() - started)

    from tastyai.recipes_mcp.server import build_server

    try:
        build_server(search).run(transport="stdio", show_banner=False)
    finally:
        search.close()


if __name__ == "__main__":
    main()
