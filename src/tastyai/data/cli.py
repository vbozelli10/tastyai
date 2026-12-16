"""Command line: `tastyai-data run all`, `tastyai-data run clean`, ..."""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable
from pathlib import Path

from tastyai.data.common import log, setup_logging
from tastyai.data.settings import Paths


def _stages() -> dict[str, Callable[[Paths], Path]]:
    from tastyai.data import clean, dedupe, index, pool, read, report, select
    from tastyai.data.enrich import stage as enrich

    return {
        "read": read.run,
        "clean": clean.run,
        "dedupe": dedupe.run,
        "pool": pool.run,
        "enrich": enrich.run,
        "select": select.run,
        "index": index.run,
        "report": report.run,
    }


STAGE_NAMES = ["read", "clean", "dedupe", "pool", "enrich", "select", "index", "report"]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="tastyai-data", description="TastyAI recipe data pipeline")
    parser.add_argument("--data-dir", type=Path, default=None, help="data folder (default: ./data)")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run one stage, several stages, or all of them in order")
    run.add_argument("stages", nargs="+", choices=[*STAGE_NAMES, "all"], metavar="STAGE",
                     help=f"one or more of: {', '.join(STAGE_NAMES)}, or all")
    sub.add_parser("download-usda", help="download USDA FoodData Central and rebuild the reference tables")
    sub.add_parser("build-usda-map", help="map frequent ingredient names to USDA foods (needs the pool)")
    sub.add_parser("export-label-sample", help="write 100 pool recipes to label by hand")
    args = parser.parse_args(argv)

    setup_logging()
    paths = Paths(args.data_dir) if args.data_dir else Paths()
    if args.command == "run":
        stages = _stages()
        names = STAGE_NAMES if "all" in args.stages else args.stages
        started = time.time()
        for name in names:
            t = time.time()
            stages[name](paths)
            log.info("stage %s done in %.1fs", name, time.time() - t)
        log.info("finished %s in %.1fs", ", ".join(names), time.time() - started)
    elif args.command == "download-usda":
        from tastyai.data.enrich import usda

        usda.build_reference(paths)
    elif args.command == "build-usda-map":
        from tastyai.data.enrich.stage import build_usda_map

        build_usda_map(paths)
    elif args.command == "export-label-sample":
        from tastyai.data.report import export_label_sample

        print(export_label_sample(paths))


if __name__ == "__main__":
    main()
