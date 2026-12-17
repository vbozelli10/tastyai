"""What is kept about a person between sessions (spec session-memory; add-session-memory tasks 1.x to 4.x).

Every test uses a memory file in a temporary folder and a clock it sets.
No model is involved anywhere in this file.
"""

import logging
import os
import sqlite3
import subprocess
import time
from datetime import UTC, datetime, timedelta

import pytest

from tastyai.agents import memory
from tastyai.agents.memory import InvalidName, MemoryStore, Remembered, Snapshot
from tastyai.data import settings as S
from tests.conftest import PROJECT_ROOT


class Clock:
    """A clock the test sets. `day` moves it to a date of December 2026."""

    def __init__(self, day=17):
        self.now = datetime(2026, 12, day, 19, 30, tzinfo=UTC)

    def __call__(self):
        return self.now

    def day(self, day):
        self.now = datetime(2026, 12, day, 19, 30, tzinfo=UTC)

    def tick(self, seconds=60):
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return MemoryStore(tmp_path / "memory" / "memory.sqlite3", clock=clock)


def chosen(recipe_id="rnlg-90942", title="Quick And Easy Chicken Parmesan"):
    return {"id": recipe_id, "title": title}


def session(session_id="s1", description="low-carb Italian dinner"):
    return {"session_id": session_id, "description": description}


def stored_text(path) -> str:
    """Every value in the memory file, as one text."""
    connection = sqlite3.connect(path)
    try:
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return "\n".join(str(value) for table in tables for row in connection.execute(f"SELECT * FROM {table}") for value in row)
    finally:
        connection.close()


# ---------------------------------------------------------------- 1. setup


def test_memory_settings():
    assert (S.MEMORY_MAX_CHOSEN, S.MEMORY_CHOSEN_SHOWN, S.MEMORY_MAX_SESSIONS, S.MEMORY_MAX_AVOID) == (10, 5, 5, 20)
    assert (S.MEMORY_DESCRIPTION_MAX_CHARS, S.MEMORY_NAME_MAX_CHARS, S.MEMORY_LOCK_TIMEOUT_S) == (80, 40, 2)
    assert S.MEMORY_DEFAULT_USER == "default" and S.MEMORY_FILE_VERSION == 1


def test_the_memory_file(tmp_path):
    assert S.Paths(tmp_path).memory == tmp_path / "memory" / "memory.sqlite3"
    ignored = subprocess.run(
        ["git", "check-ignore", "-v", "data/memory/memory.sqlite3"], cwd=PROJECT_ROOT, capture_output=True, text=True
    )
    assert ignored.returncode == 0 and "data/memory/" in ignored.stdout


def test_an_empty_memory():
    empty = Remembered()
    assert empty.restrictions == [] and empty.avoid_ingredients == [] and empty.language == ""
    assert empty.chosen == [] and empty.sessions == [] and not empty.has_something
    assert Remembered(language="es").has_something is False  # a language alone is nothing to tell
    assert Remembered(vegetarian=True).has_something and Remembered(vegetarian=True).restrictions == ["vegetarian"]


# ---------------------------------------------------------------- 2. the file and the people


def test_first_use(tmp_path, clock):
    """Scenarios "First use" and "The file is not in the repository"."""
    paths = S.Paths(tmp_path / "data")
    assert not paths.memory.parent.exists()
    result = MemoryStore(paths.memory, clock=clock).save("ana", {"vegetarian": True})
    assert result.status == "saved" and paths.memory.is_file()
    assert paths.memory.is_relative_to(paths.data_dir)  # under the data folder, which git ignores (see above)
    connection = sqlite3.connect(paths.memory)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    connection.close()
    assert tables == {"people", "chosen_recipes", "sessions"}


def test_reading_creates_nothing(tmp_path):
    path = tmp_path / "memory" / "memory.sqlite3"
    assert MemoryStore(path).read("ana") == Remembered() and not path.parent.exists()


def test_upper_and_lower_case(store):
    """Scenario "Upper and lower case"."""
    assert memory.clean_name("Ana") == "ana" and memory.clean_name("ana_2-b") == "ana_2-b"
    store.save(memory.clean_name("Ana"), {"vegetarian": True})
    assert store.read(memory.clean_name("ana")).vegetarian
    assert memory.clean_name("a" * 40) == "a" * 40


@pytest.mark.parametrize("name", ["../ana", "", "ana maria", "a" * 41, "ana;drop", "ána/", None, 7])
def test_a_name_that_is_not_accepted(name, tmp_path):
    """Scenario "A name that is not accepted": refused before anything is read or written."""
    with pytest.raises(InvalidName) as refused:
        memory.clean_name(name)
    assert "letters, digits, hyphens and underscores" in str(refused.value) and "40" in str(refused.value)
    assert list(tmp_path.iterdir()) == []


def test_a_person_with_nothing_saved(store):
    """Scenario "A person with nothing saved"."""
    store.save("ana", {"vegetarian": True})
    nobody = store.read("carla")
    assert nobody == Remembered() and not nobody.has_something


def test_two_people(store):
    """Scenario "Two people"."""
    store.save("ana", {"vegetarian": True, "avoid_ingredients": ["mushrooms"]})
    assert store.read("bruno").restrictions == [] and store.read("bruno").avoid_ingredients == []
    store.save("bruno", {"dairy_free": True})
    assert store.read("ana").restrictions == ["vegetarian"] and store.read("bruno").restrictions == ["dairy_free"]


# ---------------------------------------------------------------- 3. saving and reading


def test_restrictions_and_ingredients_to_avoid(tmp_path, clock):
    """Scenario "Restrictions and ingredients to avoid", read by a store opened anew."""
    path = tmp_path / "memory.sqlite3"
    MemoryStore(path, clock=clock).save("ana", {"vegetarian": True, "avoid_ingredients": ["mushrooms"]})
    again = MemoryStore(path).read("ana")
    assert again.restrictions == ["vegetarian"] and again.avoid_ingredients == ["mushrooms"]
    assert not again.low_carb and not again.dairy_free and again.reason == ""


def test_the_language(tmp_path):
    """Scenario "The language"."""
    path = tmp_path / "memory.sqlite3"
    MemoryStore(path).save("ana", {"language": "es"})
    assert MemoryStore(path).read("ana").language == "es"


def test_a_restriction_is_dropped(store):
    """Scenario "A restriction is dropped"."""
    store.save("ana", {"vegetarian": True, "low_carb": True, "language": "es"})
    store.save("ana", {"low_carb": True, "language": "en"})
    after = store.read("ana")
    assert after.restrictions == ["low_carb"] and after.language == "en"


def test_an_ingredient_is_no_longer_avoided(store):
    """Scenario "An ingredient is no longer avoided"."""
    store.save("ana", {"avoid_ingredients": ["mushrooms", "olives"]})
    store.save("ana", {"avoid_ingredients": ["olives"]})
    assert store.read("ana").avoid_ingredients == ["olives"]


def test_a_recipe_chosen(store):
    """Scenario "A recipe chosen"."""
    result = store.save("ana", {"chosen": chosen(), "session": session()})
    recipe = store.read("ana").chosen[0]
    assert (recipe.id, recipe.title, recipe.date) == ("rnlg-90942", "Quick And Easy Chicken Parmesan", "2026-12-17")
    assert recipe.chosen_at == "2026-12-17T19:30:00+00:00" and recipe.session_id == "s1"
    assert result.remembered == store.read("ana")  # a save says what the memory holds after it


def test_recipes_in_order(store, clock):
    """Scenario "Recipes in order"."""
    clock.day(15)
    store.save("ana", {"chosen": chosen("soup", "Tomato Soup")})
    clock.day(17)
    store.save("ana", {"chosen": chosen("pasta", "Pasta Primavera")})
    assert [r.id for r in store.read("ana").chosen] == ["pasta", "soup"]


def test_two_recipes_in_the_same_second_keep_their_order(store):
    store.save("ana", {"chosen": chosen("first", "First")})
    store.save("ana", {"chosen": chosen("second", "Second")})
    assert [r.id for r in store.read("ana").chosen] == ["second", "first"]


def test_the_same_recipe_chosen_again(store, clock):
    """Scenario "The same recipe chosen again"."""
    clock.day(10)
    store.save("ana", {"chosen": chosen()})
    store.save("ana", {"chosen": chosen("other", "Other")})
    clock.day(17)
    store.save("ana", {"chosen": chosen()})
    recipes = store.read("ana").chosen
    assert [(r.id, r.date) for r in recipes] == [("rnlg-90942", "2026-12-17"), ("other", "2026-12-10")]


def test_the_eleventh_recipe(store, clock):
    """Scenario "The eleventh recipe"."""
    for number in range(1, 12):
        clock.tick()
        store.save("ana", {"chosen": chosen(f"r{number}", f"Recipe {number}")})
    recipes = store.read("ana").chosen
    assert len(recipes) == 10 and [r.id for r in recipes] == [f"r{n}" for n in range(11, 1, -1)]
    assert "r1" not in stored_text(store.path).split("\n")  # gone from the file, not only from what is read


def test_a_session(store):
    """Scenarios "A session" and "A session that searched"."""
    store.save("ana", {"language": "en", "session": session("s1", "quick pasta dinner")})
    record = store.read("ana").sessions[0]
    assert (record.session_id, record.date, record.description, record.language) == ("s1", "2026-12-17", "quick pasta dinner", "en")


def test_saved_several_times(store, clock):
    """Scenario "Saved several times": one record, with the latest words and the first date."""
    for words in ("dinner", "italian dinner", "quick italian dinner", "quick italian dinner"):
        clock.tick(3600 * 5)  # the fourth save is on the next day
        store.save("ana", {"session": session("s1", words)})
    sessions = store.read("ana").sessions
    assert len(sessions) == 1 and sessions[0].description == "quick italian dinner"
    assert sessions[0].started_at < sessions[0].updated_at and sessions[0].date == "2026-12-18"


def test_a_session_with_only_a_greeting(store):
    """Scenario "A session with only a greeting": the save is given no session, so none is recorded."""
    store.save("ana", {"language": "en"})
    assert store.read("ana").sessions == [] and store.read("ana").language == "en"


def test_the_sixth_session(store, clock):
    """Scenario "The sixth session"."""
    for number in range(1, 7):
        clock.day(10 + number)
        store.save("ana", {"session": session(f"s{number}", f"dinner {number}")})
    sessions = store.read("ana").sessions
    assert [s.session_id for s in sessions] == ["s6", "s5", "s4", "s3", "s2"]
    assert "dinner 1" not in stored_text(store.path)


def test_a_long_description_of_a_session(store):
    """Scenario "A long description of a session"."""
    words = "a very long description of a dinner " * 3 + "\n" + "on a second line " * 5
    assert len(words) > 190
    store.save("ana", {"session": session("s1", words)})
    stored = store.read("ana").sessions[0].description
    assert len(stored) <= 80 and "\n" not in stored and stored.startswith("a very long description of a dinner a very")


def test_at_most_20_ingredients_to_avoid(store):
    store.save("ana", {"avoid_ingredients": [f"ingredient {n}" for n in range(25)] + ["Ingredient 0", " "]})
    assert store.read("ana").avoid_ingredients == [f"ingredient {n}" for n in range(20)]


STATE = {
    "messages": [
        {"role": "user", "content": "I'm vegetarian and I hate mushrooms, my doctor says so"},
        {"role": "assistant", "content": "Here are three vegetarian dinners without mushrooms."},
    ],
    "user_message": "I'm vegetarian and I hate mushrooms, my doctor says so",
    "preferences": {"description": "vegetarian dinner", "max_total_minutes": 30, "max_carbs_g": 20, "max_kcal": 600},
    "vegetarian": True,
    "avoid_ingredients": ["mushrooms"],
    "max_total_minutes": 30,
    "max_carbs_g": 20,
    "max_kcal": 600,
    "language": "en",
    "shown": [{"id": "a", "title": "Lentil Curry"}, {"id": "b", "title": "Bean Chili"}, {"id": "c", "title": "Veggie Bake"}],
    "chosen": {"id": "b", "title": "Bean Chili", "directions": ["Simmer 30 minutes."], "ingredients": ["2 cans beans"]},
    "session": {"session_id": "s1", "description": "vegetarian dinner", "turns": 4},
}


def test_no_message_is_stored(store):
    """Scenario "No message is stored": a save handed a whole state keeps only the named values."""
    store.save("ana", STATE)
    text = stored_text(store.path)
    assert "mushrooms" in text and "ana" in text
    for word in ("doctor", "hate", "says", "Here are three"):
        assert word not in text
    assert store.read("ana").restrictions == ["vegetarian"]


def test_a_time_limit_is_not_stored(store):
    """Scenario "A time limit is not stored"."""
    store.save("ana", STATE)
    text = stored_text(store.path)
    assert "30" not in text.replace("19:30:00", "") and "600" not in text and "Simmer" not in text
    assert set(Snapshot.model_fields) == {"low_carb", "vegetarian", "dairy_free", "avoid_ingredients", "language", "chosen", "session"}
    assert set(Remembered.model_fields) - {"reason"} == set(Snapshot.model_fields) - {"chosen", "session"} | {"chosen", "sessions"}


def test_a_recipe_that_was_only_suggested(store):
    """Scenario "A recipe that was only suggested"."""
    store.save("ana", STATE)
    assert [r.title for r in store.read("ana").chosen] == ["Bean Chili"]
    text = stored_text(store.path)
    assert "Lentil Curry" not in text and "Veggie Bake" not in text


def test_saving_without_a_model(store, monkeypatch):
    """Scenario "Saving without a model": the store has no model, and the module reaches for none."""
    import socket

    def no_network(*_, **__):
        raise AssertionError("the memory made a request")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    store.save("ana", STATE)
    assert store.read("ana").has_something
    source = (PROJECT_ROOT / "src/tastyai/agents/memory.py").read_text()
    imports = [line for line in source.splitlines() if line.startswith(("import ", "from "))]
    assert not [line for line in imports if any(word in line for word in ("llm", "langchain", "httpx", "openai", "prompts"))]
    assert "model" not in MemoryStore.__init__.__code__.co_varnames


# ---------------------------------------------------------------- 4. forgetting, sudden stops and failures


def full(store, name):
    store.save(name, {"vegetarian": True, "avoid_ingredients": ["mushrooms"], "language": "es", "chosen": chosen(), "session": session(f"s-{name}")})


def test_forgetting(store):
    """Scenarios "Forgetting" and "Another person is untouched"."""
    full(store, "ana")
    full(store, "bruno")
    before = store.read("bruno")
    result = store.forget("ana")
    assert result.status == "saved" and result.remembered == Remembered()
    assert store.read("ana") == Remembered()
    assert store.read("bruno") == before and before.has_something
    assert "s-ana" not in stored_text(store.path) and "s-bruno" in stored_text(store.path)


def test_nothing_to_forget(store, tmp_path):
    """Scenario "Nothing to forget"."""
    assert store.forget("nobody").status == "saved" and store.read("nobody") == Remembered()
    assert "nobody" not in stored_text(store.path)


def test_a_save_that_fails_half_way(store, monkeypatch):
    """Scenario "A save that fails half way": the restrictions were written, the recipe was not, so nothing is."""
    store.save("ana", {"vegetarian": True})
    before = store.read("ana")

    def fails(*_):
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(store, "_write_chosen", fails)
    result = store.save("ana", {"low_carb": True, "chosen": chosen()})
    assert (result.status, result.reason, result.detail) == ("failed", "error", "RuntimeError")
    assert store.read("ana") == before and store.read("ana").restrictions == ["vegetarian"]


def test_the_program_is_stopped_between_two_saves(store):
    """Scenario "The program is stopped between two saves": what a save returned is on disk, with nothing to close."""
    store.save("ana", {"vegetarian": True})
    store.save("ana", {"vegetarian": True, "avoid_ingredients": ["olives"]})
    # Another program opens the file while this one still holds its store, and never saw a "close".
    other = sqlite3.connect(store.path)
    row = other.execute("SELECT vegetarian, avoid_ingredients FROM people WHERE name = 'ana'").fetchone()
    other.close()
    assert row == (1, '["olives"]')
    assert not list(store.path.parent.glob("*-journal")) and not list(store.path.parent.glob("*-wal"))


def test_a_file_that_cannot_be_read(tmp_path, caplog):
    """Scenario "A file that cannot be read"."""
    path = tmp_path / "memory.sqlite3"
    path.write_bytes(b"this is not a memory file, it is a shopping list\n" * 40)
    before = path.read_bytes()
    store = MemoryStore(path)
    with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
        read = store.read("ana")
    assert read.reason == "unreadable" and not read.has_something
    assert len([r for r in caplog.records if "memory not read (unreadable)" in r.getMessage()]) == 1
    saved, forgotten = store.save("ana", {"vegetarian": True}), store.forget("ana")
    assert (saved.status, saved.reason) == ("failed", "unreadable") == (forgotten.status, forgotten.reason)
    assert path.read_bytes() == before  # left as it was


def test_a_database_of_something_else_is_not_used(tmp_path):
    path = tmp_path / "memory.sqlite3"
    other = sqlite3.connect(path)
    other.execute("CREATE TABLE shopping (item TEXT)")
    other.commit()
    other.close()
    before = path.read_bytes()
    store = MemoryStore(path)
    assert store.read("ana").reason == "unreadable" and store.save("ana", {"vegetarian": True}).reason == "unreadable"
    assert path.read_bytes() == before


def test_a_file_from_a_newer_version(tmp_path, clock, caplog):
    """Scenario "A file from a newer version"."""
    path = tmp_path / "memory.sqlite3"
    MemoryStore(path, clock=clock).save("ana", {"vegetarian": True})
    newer = sqlite3.connect(path)
    newer.execute("PRAGMA user_version = 2")
    newer.close()
    before = path.read_bytes()
    store = MemoryStore(path)
    with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
        read, saved = store.read("ana"), store.save("ana", {"dairy_free": True})
    assert read.reason == "newer_version" and read.restrictions == []
    assert (saved.status, saved.reason) == ("failed", "newer_version")
    assert path.read_bytes() == before
    assert [("not read" in r.getMessage(), "not saved" in r.getMessage()) for r in caplog.records] == [(True, False), (False, True)]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_folder_that_cannot_be_written(tmp_path, caplog):
    """Scenario "A folder that cannot be written"."""
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(0o500)
    try:
        store = MemoryStore(folder / "memory" / "memory.sqlite3")
        with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
            saved = store.save("ana", {"vegetarian": True})
        assert (saved.status, saved.reason) == ("failed", "not_writable") and saved.detail
        assert len([r for r in caplog.records if "memory not saved (not_writable)" in r.getMessage()]) == 1
        assert store.read("ana") == Remembered()
        direct = MemoryStore(folder / "memory.sqlite3").save("ana", {"vegetarian": True})
        assert (direct.status, direct.reason) == ("failed", "not_writable")
    finally:
        folder.chmod(0o700)


def test_another_program_holds_the_file(store, caplog):
    """Scenario "Another program holds the file"."""
    store.save("ana", {"vegetarian": True})
    other = sqlite3.connect(store.path, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    try:
        started = time.monotonic()
        with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
            saved = store.save("ana", {"dairy_free": True})
        waited = time.monotonic() - started
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert (saved.status, saved.reason) == ("failed", "locked") and 1.5 < waited < 3
    assert len([r for r in caplog.records if "memory not saved (locked)" in r.getMessage()]) == 1
    assert store.read("ana").restrictions == ["vegetarian"]  # as it was
    assert store.save("ana", {"dairy_free": True}).status == "saved"  # the next save goes through


def test_nothing_raises(tmp_path):
    """4.8: whatever is wrong with the file or the values, the caller gets a result."""
    folder = tmp_path / "is-a-folder.sqlite3"
    folder.mkdir()
    store = MemoryStore(folder)
    assert store.read("ana").reason in ("unreadable", "not_writable", "error")
    assert store.save("ana", {"vegetarian": True}).status == "failed" and store.forget("ana").status == "failed"
    good = MemoryStore(tmp_path / "memory.sqlite3")
    assert good.save("ana", {"chosen": "not a recipe"}).status == "failed"  # values that are not a snapshot
    assert good.read("ana") == Remembered()
