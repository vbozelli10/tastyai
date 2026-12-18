"""The evaluation catalog: a fixed subset of the real catalog that every run searches (add-evaluation-suite, D3).

It is built once, on the machine that has the full index, and committed: about 600
recipes that hold good answers to the cases and distractors around them. Every run,
here and in CI, builds its search index from it and searches the same recipes.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from tastyai.data import settings as S
from tastyai.data.search import Filters
from tastyai.data.settings import Paths
from tastyai.evals.cases import Case, Constraints
from tastyai.evals.checks import contains_ingredient

CATALOG_FILE = S.EVALS_DIR / "catalog.parquet"
READY_MARK = "ready"  # written in an index folder once its index is complete


class CatalogMissing(RuntimeError):
    """The evaluation catalog is not there: the message says how to build it."""


class Searcher(Protocol):
    def search(self, query: str, filters: Filters | None = None, limit: int | None = None) -> list[dict]: ...


@dataclass(frozen=True)
class Built:
    path: Path
    rows: int
    wanted: int  # ids that hold answers to the cases
    distractors: int


def info_path(catalog: Path) -> Path:
    return catalog.with_suffix(".json")


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def filters_for(constraints: Constraints, max_minutes: int | None = None) -> Filters:
    return Filters(
        max_total_minutes=max_minutes if max_minutes is not None else constraints.max_minutes,
        low_carb="low_carb" in constraints.diet,
        vegetarian="vegetarian" in constraints.diet,
        dairy_free="dairy_free" in constraints.diet,
    )


def searches(case: Case) -> list[tuple[str, Constraints, int | None]]:
    """What the catalog is searched for, for one case: (text, constraints, a time limit of its own)."""
    out: list[tuple[str, Constraints, int | None]] = []
    for _, n, message in case.messages():
        if message.query is None and message.expect.action != "search":
            continue
        text = message.query or message.say
        constraints = case.constraints_at(n)
        out.append((text, constraints, None))
        if message.expect.quicker:  # recipes quick enough for "something quicker"
            out.append((text, constraints, S.QUICKER_DEFAULT_MAX_MINUTES))
    return out


def wanted_ids(cases: list[Case], searcher: Searcher, names: dict[str, list[str]]) -> list[str]:
    """The best ids for each search of each case, then the ids the cases name. In order, without repeats."""
    ids: list[str] = []
    for case in cases:
        for text, constraints, limit in searches(case):
            want = S.EVAL_IDS_PER_SEARCH
            hits = searcher.search(text, filters_for(constraints, limit), limit=want * 4 if constraints.avoid else want)
            kept = [
                h["id"]
                for h in hits
                if not any(contains_ingredient(a, names.get(h["id"], [])) for a in constraints.avoid)
            ][:want]
            ids += [i for i in kept if i not in ids]
        ids += [i for i in case.extra_ids if i not in ids]
    return ids


def distractors(rows: list[dict[str, Any]], taken: set[str], count: int, seed: int = S.EVAL_CATALOG_SEED) -> list[str]:
    """`count` ids not taken, drawn with a fixed seed, in turn from each cuisine and meal type."""
    groups: dict[tuple[str, str], list[str]] = {}
    for row in sorted(rows, key=lambda r: r["id"]):
        if row["id"] not in taken:
            groups.setdefault((row["cuisine"] or "", row["meal_type"] or ""), []).append(row["id"])
    rng = random.Random(seed)
    order = sorted(groups)
    for key in order:
        rng.shuffle(groups[key])
    rng.shuffle(order)
    picked: list[str] = []
    while len(picked) < count and any(groups[k] for k in order):
        for key in order:
            if groups[key] and len(picked) < count:
                picked.append(groups[key].pop())
    return picked


def build(
    cases: list[Case],
    searcher: Searcher,
    source: Path,
    out: Path = CATALOG_FILE,
    max_rows: int = S.EVAL_CATALOG_MAX_ROWS,
) -> Built:
    """Write the evaluation catalog for `cases` from the catalog at `source`, searched with `searcher`."""
    import polars as pl

    catalog = pl.read_parquet(source)
    names = dict(zip(catalog["id"].to_list(), catalog["ingredient_names"].to_list(), strict=True))
    wanted = wanted_ids(cases, searcher, names)
    unknown = [i for i in wanted if i not in names]
    if unknown:
        raise ValueError(f"ids not in the catalog: {', '.join(unknown[:5])}")
    if len(wanted) > max_rows:
        raise ValueError(f"the cases want {len(wanted)} recipes, more than the {max_rows} the catalog may hold")
    rows = catalog.select("id", "cuisine", "meal_type").to_dicts()
    extra = distractors(rows, set(wanted), max_rows - len(wanted))
    chosen = set(wanted) | set(extra)
    subset = catalog.filter(pl.col("id").is_in(list(chosen))).sort("id")
    out.parent.mkdir(parents=True, exist_ok=True)
    subset.write_parquet(out)
    info = {
        "rows": subset.height,
        "wanted": len(wanted),
        "distractors": len(extra),
        "source_rows": catalog.height,
        "source_sha256": file_hash(source),
        "cases": sorted(c.id for c in cases),
        "built": datetime.now(UTC).date().isoformat(),
    }
    info_path(out).write_text(json.dumps(info, indent=2) + "\n")
    return Built(out, subset.height, len(wanted), len(extra))


def require(catalog: Path = CATALOG_FILE) -> Path:
    if not catalog.exists():
        raise CatalogMissing(
            f"The evaluation catalog is missing: {catalog}. Build it with `tastyai-eval build-catalog` "
            "(it needs the full search index: `tastyai-data run all`)."
        )
    return catalog


def index_paths(catalog: Path = CATALOG_FILE, root: Path | None = None) -> Paths:
    """Where the index of this catalog is kept: one folder for each version of the file."""
    root = root or Paths().evals / "index"
    return Paths(root / file_hash(require(catalog))[:16])


def ensure_index(catalog: Path = CATALOG_FILE, root: Path | None = None) -> tuple[Paths, bool]:
    """The data folder of the evaluation catalog's index, built when missing. Returns (paths, built now)."""
    from tastyai.data import index

    paths = index_paths(catalog, root)
    mark = paths.data_dir / READY_MARK
    if mark.exists():
        return paths, False
    if paths.data_dir.exists():  # an index left half built
        shutil.rmtree(paths.data_dir)
    paths.catalog.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(catalog, paths.catalog)
    index.run(paths)
    mark.write_text("")
    return paths, True


def load_rows(catalog: Path = CATALOG_FILE) -> dict[str, dict[str, Any]]:
    """The recipes of the evaluation catalog, by id: what the checks and the judge read."""
    import polars as pl

    return {row["id"]: row for row in pl.read_parquet(require(catalog)).to_dicts()}
