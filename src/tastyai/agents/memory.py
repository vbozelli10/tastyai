"""What the assistant keeps about a person between sessions (change add-session-memory).

One SQLite file, three tables (design D5). The orchestrator reads a person's memory
once, when a session starts, and saves after a turn in which something changed.

- `Remembered`: what is kept for one person. Nothing else is (D2).
- `Snapshot`: the values of a session a save is given. Whatever else it is handed is dropped.
- `MemoryStore`: read, save and forget. None of them raises: each returns a result
  with a reason (D13).

Nothing here knows about conversations or models. Saving and reading make no model call.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

_NAME = re.compile(r"[A-Za-z0-9_-]+")
NAME_RULE = (
    f"A name may hold letters, digits, hyphens and underscores, at most {S.MEMORY_NAME_MAX_CHARS} characters."
)
Reason = Literal["", "unreadable", "newer_version", "not_writable", "locked", "error"]

_SCHEMA = """
CREATE TABLE people (
    name TEXT PRIMARY KEY,
    low_carb INTEGER NOT NULL,
    vegetarian INTEGER NOT NULL,
    dairy_free INTEGER NOT NULL,
    avoid_ingredients TEXT NOT NULL,
    language TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE chosen_recipes (
    name TEXT NOT NULL,
    recipe_id TEXT NOT NULL,
    title TEXT NOT NULL,
    chosen_at TEXT NOT NULL,
    session_id TEXT NOT NULL,
    PRIMARY KEY (name, recipe_id)
);
CREATE TABLE sessions (
    session_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    description TEXT NOT NULL,
    language TEXT NOT NULL
);
"""
_TABLES = {"people", "chosen_recipes", "sessions"}


class InvalidName(ValueError):
    """The name given for a person is not one the memory accepts."""


def clean_name(name: Any) -> str:
    """The name as the memory keeps it: lowercase. Raises InvalidName for anything else (D4)."""
    text = name if isinstance(name, str) else ""
    if not _NAME.fullmatch(text) or len(text) > S.MEMORY_NAME_MAX_CHARS:
        raise InvalidName(f'"{name}" cannot be used as a name. {NAME_RULE}')
    return text.lower()


def one_line(text: Any, limit: int) -> str:
    """Text on one line, cut to `limit` characters."""
    return " ".join(str(text or "").split())[:limit].strip()


# ---------------------------------------------------------------- the records


class ChosenRecipe(BaseModel):
    """A recipe the person chose. The recipe itself is read from the catalog, by this id."""

    id: str
    title: str
    chosen_at: str  # UTC, ISO 8601
    session_id: str = ""

    @property
    def date(self) -> str:
        return self.chosen_at[:10]


class SessionRecord(BaseModel):
    """One line about a session that searched or chose: when, and what was looked for."""

    session_id: str
    started_at: str  # UTC, ISO 8601
    updated_at: str = ""
    description: str = ""
    language: str = ""

    @property
    def date(self) -> str:
        return self.started_at[:10]


class Remembered(BaseModel):
    """Everything kept for one person (D2). `reason` says why it is empty when it could not be read."""

    low_carb: bool = False
    vegetarian: bool = False
    dairy_free: bool = False
    avoid_ingredients: list[str] = Field(default_factory=list)
    language: str = ""  # a code ("es"); empty when no session has shown one
    chosen: list[ChosenRecipe] = Field(default_factory=list)  # most recent first
    sessions: list[SessionRecord] = Field(default_factory=list)  # most recent first
    reason: Reason = ""

    @property
    def restrictions(self) -> list[str]:
        """The diet restrictions in force, by their field names."""
        return [name for name in ("low_carb", "vegetarian", "dairy_free") if getattr(self, name)]

    @property
    def has_something(self) -> bool:
        """True when there is something to tell a returning person. A language alone is not."""
        return bool(self.restrictions or self.avoid_ingredients or self.chosen or self.sessions)


class ChosenNow(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    title: str

    @field_validator("title", mode="before")
    @classmethod
    def _one_line(cls, value: Any) -> str:
        return one_line(value, 200)


class SessionNow(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: str
    description: str = ""

    @field_validator("description", mode="before")
    @classmethod
    def _cut(cls, value: Any) -> str:
        return one_line(value, S.MEMORY_DESCRIPTION_MAX_CHARS)


class Snapshot(BaseModel):
    """What one save writes. It names the values of D2 and drops anything else it is given."""

    model_config = ConfigDict(extra="ignore")

    low_carb: bool = False
    vegetarian: bool = False
    dairy_free: bool = False
    avoid_ingredients: list[str] = Field(default_factory=list)
    language: str = ""
    chosen: ChosenNow | None = None  # a recipe chosen since the last save
    session: SessionNow | None = None  # the session, once it searched or chose

    @field_validator("avoid_ingredients", mode="before")
    @classmethod
    def _limit(cls, value: Any) -> list[str]:
        words: list[str] = []
        for item in value or []:
            word = one_line(item, 60).lower()
            if word and word not in words:
                words.append(word)
        return words[: S.MEMORY_MAX_AVOID]

    def profile(self) -> dict[str, Any]:
        """The part a save replaces: the restrictions, the ingredients to avoid and the language."""
        return self.model_dump(include={"low_carb", "vegetarian", "dairy_free", "avoid_ingredients", "language"})


class SaveResult(BaseModel):
    """What a save or a deletion led to. `remembered` is the person's memory after it."""

    status: Literal["saved", "failed"]
    reason: Reason = ""
    detail: str = ""
    remembered: Remembered | None = None


class _Unusable(Exception):
    def __init__(self, reason: Reason, detail: str):
        super().__init__(detail)
        self.reason, self.detail = reason, detail


# ---------------------------------------------------------------- the store


class MemoryStore:
    """The memory file. Every call opens the file, does one thing and closes it.

    A save is one transaction: all of it is written, or none (D5). What has been
    saved is on disk when the call returns, so a session can be closed at any moment.
    """

    def __init__(self, path: Path, *, clock: Callable[[], datetime] | None = None):
        self.path = Path(path)
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> str:
        return self._clock().astimezone(UTC).isoformat(timespec="seconds")

    # -- opening ---------------------------------------------------------

    @contextmanager
    def _open(self, *, write: bool) -> Iterator[sqlite3.Connection | None]:
        """A connection to a usable memory file, or None when there is no file to read.

        Raises _Unusable with the reason. Never creates, repairs or replaces a file
        it cannot use: it may hold what the person wants back.
        """
        if not write and not self.path.exists():
            yield None
            return
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=S.MEMORY_LOCK_TIMEOUT_S, isolation_level=None)
        except (OSError, sqlite3.Error) as e:
            raise _Unusable("not_writable" if write else "unreadable", str(e)) from e
        try:
            try:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                if version > S.MEMORY_FILE_VERSION:
                    raise _Unusable("newer_version", f"the file has version {version}")
                if version == 0 and tables:
                    raise _Unusable("unreadable", "the file is a database of something else")
                if version == S.MEMORY_FILE_VERSION and not _TABLES <= tables:
                    raise _Unusable("unreadable", "the file lacks a table of the memory")
                if version == 0:
                    if not write:
                        yield None
                        return
                    connection.execute("BEGIN IMMEDIATE")
                    for statement in _SCHEMA.split(";"):
                        if statement.strip():
                            connection.execute(statement)
                    connection.execute(f"PRAGMA user_version = {S.MEMORY_FILE_VERSION}")
                    connection.execute("COMMIT")
                yield connection
            except sqlite3.OperationalError as e:
                text = str(e).lower()
                if "locked" in text or "busy" in text:
                    raise _Unusable("locked", str(e)) from e
                if "readonly" in text or "unable to open" in text:
                    raise _Unusable("not_writable", str(e)) from e
                raise _Unusable("error", str(e)) from e
            except sqlite3.DatabaseError as e:  # "file is not a database"
                raise _Unusable("unreadable", str(e)) from e
        finally:
            connection.close()

    # -- reading ---------------------------------------------------------

    @staticmethod
    def _load(connection: sqlite3.Connection, name: str) -> Remembered:
        row = connection.execute(
            "SELECT low_carb, vegetarian, dairy_free, avoid_ingredients, language FROM people WHERE name = ?", (name,)
        ).fetchone()
        chosen = connection.execute(
            "SELECT recipe_id, title, chosen_at, session_id FROM chosen_recipes WHERE name = ? "
            "ORDER BY chosen_at DESC, rowid DESC LIMIT ?",
            (name, S.MEMORY_MAX_CHOSEN),
        ).fetchall()
        sessions = connection.execute(
            "SELECT session_id, started_at, updated_at, description, language FROM sessions WHERE name = ? "
            "ORDER BY started_at DESC, rowid DESC LIMIT ?",
            (name, S.MEMORY_MAX_SESSIONS),
        ).fetchall()
        low_carb, vegetarian, dairy_free, avoid, language = row or (0, 0, 0, "[]", "")
        return Remembered(
            low_carb=bool(low_carb),
            vegetarian=bool(vegetarian),
            dairy_free=bool(dairy_free),
            avoid_ingredients=json.loads(avoid),
            language=language,
            chosen=[ChosenRecipe(id=i, title=t, chosen_at=at, session_id=s) for i, t, at, s in chosen],
            sessions=[
                SessionRecord(session_id=i, started_at=start, updated_at=up, description=d, language=lang)
                for i, start, up, d, lang in sessions
            ],
        )

    def read(self, name: str) -> Remembered:
        """What is remembered for a person. An empty memory, with the reason, when it cannot be read."""
        try:
            with self._open(write=False) as connection:
                return self._load(connection, name) if connection else Remembered()
        except _Unusable as e:
            log.warning("memory not read (%s): %s", e.reason, e.detail)
            return Remembered(reason=e.reason)
        except Exception as e:  # a failure gives a result, not an error
            log.warning("memory not read (error): %s", e)
            return Remembered(reason="error")

    # -- saving ----------------------------------------------------------

    def _write(self, connection: sqlite3.Connection, name: str, snapshot: Snapshot, now: str) -> None:
        self._write_profile(connection, name, snapshot, now)
        if snapshot.chosen:
            self._write_chosen(connection, name, snapshot, now)
        if snapshot.session:
            self._write_session(connection, name, snapshot, now)

    @staticmethod
    def _write_profile(connection: sqlite3.Connection, name: str, snapshot: Snapshot, now: str) -> None:
        connection.execute(
            "INSERT OR REPLACE INTO people VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                int(snapshot.low_carb),
                int(snapshot.vegetarian),
                int(snapshot.dairy_free),
                json.dumps(snapshot.avoid_ingredients, ensure_ascii=False),
                snapshot.language,
                now,
            ),
        )

    @staticmethod
    def _write_chosen(connection: sqlite3.Connection, name: str, snapshot: Snapshot, now: str) -> None:
        chosen, session_id = snapshot.chosen, snapshot.session.session_id if snapshot.session else ""
        # Chosen again: one row for the recipe, with the newest date.
        connection.execute("DELETE FROM chosen_recipes WHERE name = ? AND recipe_id = ?", (name, chosen.id))
        connection.execute(
            "INSERT INTO chosen_recipes VALUES (?, ?, ?, ?, ?)", (name, chosen.id, chosen.title, now, session_id)
        )
        connection.execute(
            "DELETE FROM chosen_recipes WHERE name = ? AND rowid NOT IN ("
            "SELECT rowid FROM chosen_recipes WHERE name = ? ORDER BY chosen_at DESC, rowid DESC LIMIT ?)",
            (name, name, S.MEMORY_MAX_CHOSEN),
        )

    @staticmethod
    def _write_session(connection: sqlite3.Connection, name: str, snapshot: Snapshot, now: str) -> None:
        session = snapshot.session
        connection.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (session_id) DO UPDATE SET "
            "updated_at = excluded.updated_at, description = excluded.description, language = excluded.language",
            (session.session_id, name, now, now, session.description, snapshot.language),
        )
        connection.execute(
            "DELETE FROM sessions WHERE name = ? AND rowid NOT IN ("
            "SELECT rowid FROM sessions WHERE name = ? ORDER BY started_at DESC, rowid DESC LIMIT ?)",
            (name, name, S.MEMORY_MAX_SESSIONS),
        )

    def save(self, name: str, snapshot: Snapshot | dict[str, Any]) -> SaveResult:
        """Save the values of a session for a person, all of them or none."""
        return self._change(name, lambda connection, now: self._write(connection, name, Snapshot.model_validate(snapshot), now))

    def forget(self, name: str) -> SaveResult:
        """Delete everything stored for a person. Nobody else's memory changes."""

        def delete(connection: sqlite3.Connection, now: str) -> None:
            for table in sorted(_TABLES):
                connection.execute(f"DELETE FROM {table} WHERE name = ?", (name,))

        return self._change(name, delete)

    def _change(self, name: str, change: Callable[[sqlite3.Connection, str], None]) -> SaveResult:
        try:
            with self._open(write=True) as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    change(connection, self._now())
                    remembered = self._load(connection, name)
                    connection.execute("COMMIT")
                except BaseException:
                    connection.execute("ROLLBACK")
                    raise
                return SaveResult(status="saved", remembered=remembered)
        except _Unusable as e:
            log.warning("memory not saved (%s): %s", e.reason, e.detail)
            return SaveResult(status="failed", reason=e.reason, detail=e.detail)
        except Exception as e:  # a failure gives a result, not an error
            log.warning("memory not saved (error): %s", e)
            return SaveResult(status="failed", reason="error", detail=type(e).__name__)
