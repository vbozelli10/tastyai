"""The `tastyai-chat` command (spec conversation-orchestrator; tasks 12.x)."""

import os
import shutil
import subprocess
import sys

import pytest

from tastyai.agents import cli, render
from tastyai.agents.llm import Models
from tastyai.agents.memory import MemoryStore
from tastyai.data import settings as S
from tests.scripted import call, compare, latest, reply_text, scripted, submit_found, understand


@pytest.fixture(autouse=True)
def nobody_remembered(request):
    """The tests share one data folder: each starts with no memory in it (add-session-memory)."""
    if "small_index" in request.fixturenames:
        shutil.rmtree(request.getfixturevalue("small_index")["child"].memory.parent, ignore_errors=True)


def server_running(paths) -> bool:
    found = subprocess.run(["pgrep", "-f", f"tastyai.recipes_mcp --data-dir {paths.data_dir}"], capture_output=True)
    return found.returncode == 0


class Terminal:
    """Stands in for the person at the keyboard: typed lines in, printed lines out."""

    def __init__(self, *typed, on_read=None):
        self.typed, self.printed, self.on_read = list(typed), [], on_read

    def read(self, prompt):
        if self.on_read:
            self.on_read()
        if not self.typed:
            raise EOFError
        self.printed.append(f"{prompt.strip()} {self.typed[0]}")
        return self.typed.pop(0)

    def write(self, line):
        self.printed.append(line)


def chat_models():
    orchestrator = scripted(
        understand("answer", reply="Hello! What would you like to eat?"),
        understand("search", description="low-carb italian dinner", low_carb=True),
        reply_text("Low-carb Italian, coming up.", "Which one would you like?"),
    )
    search = scripted(call("search_recipes", query="low-carb italian dinner", low_carb=True), submit_found(3))
    return Models(orchestrator=orchestrator, search=search)


# ---------------------------------------------------------------- 12.1, 12.3 Starting and ending


@pytest.mark.slow
def test_starting_and_ending(small_index):
    paths = small_index["child"]
    seen_running = []
    terminal = Terminal(
        "hello", "", "a low-carb italian dinner", "exit", "never read", on_read=lambda: seen_running.append(server_running(paths))
    )
    models = chat_models()
    cli.main(["--data-dir", str(paths.data_dir)], models=models, read=terminal.read, write=terminal.write)

    assert all(seen_running) and len(seen_running) == 4  # the command started the server itself
    assert not server_running(paths)  # and stopped it when the conversation ended
    assert terminal.typed == ["never read"]  # "exit" ended the conversation
    printed = terminal.printed
    assert printed[0] == cli.STARTING and render.GREETING in printed[1]
    hello = printed.index("you> hello")
    request = printed.index("you> a low-carb italian dinner")
    assert printed[hello + 1] == "\ntastyai> Hello! What would you like to eat?"  # no progress line for a greeting
    assert printed[request + 1] == cli.SEARCHING_LINE  # 12.3: shown while the search runs
    assert printed[request + 2].startswith("\ntastyai> Low-carb Italian, coming up.")
    assert "1. " in printed[request + 2] and printed[request + 2].endswith("Which one would you like?")
    assert printed.count(cli.SEARCHING_LINE) == 1
    assert models.orchestrator.replies == [] and models.search.replies == []


@pytest.mark.slow
def test_a_comparison_prints_no_searching_line(small_index):
    """add-recipe-comparison task 5.6: the progress line is for searches only."""
    paths = small_index["child"]
    orchestrator = scripted(
        understand("search", description="low-carb italian dinner", low_carb=True),
        reply_text("Low-carb Italian, coming up.", "Which one would you like?"),
        lambda messages: compare(latest(messages)[:2], "time"),
        reply_text("Here is how they compare.", "Would you like one of them?"),
    )
    search = scripted(call("search_recipes", query="low-carb italian dinner", low_carb=True), submit_found(3))
    terminal = Terminal("a low-carb italian dinner", "which of the first two is quicker?", "exit")
    cli.main(
        ["--data-dir", str(paths.data_dir)],
        models=Models(orchestrator=orchestrator, search=search),
        read=terminal.read,
        write=terminal.write,
    )
    printed = terminal.printed
    question = printed.index("you> which of the first two is quicker?")
    assert printed[question + 1].startswith("\ntastyai> Here is how they compare.\n\nTotal time:\n- ")
    assert printed[question + 1].endswith("Would you like one of them?")
    assert printed.count(cli.SEARCHING_LINE) == 1  # for the first message only
    assert printed.index(cli.SEARCHING_LINE) < question
    assert orchestrator.replies == [] and not server_running(paths)


@pytest.mark.slow
def test_a_conversation_in_spanish(small_index):
    """add-language-detection tasks 7.1, 7.2: the command passes the translation model on, and its own lines stay English."""
    from tests.test_orchestrator_language import spanish

    paths = small_index["child"]
    orchestrator = scripted(
        understand("search", description="low-carb italian dinner", low_carb=True, language="es"),
        reply_text("Good choice of dinner!", "Which one would you like?"),
    )
    search = scripted(call("search_recipes", query="low-carb italian dinner", low_carb=True), submit_found(3))
    translator = scripted(spanish())
    terminal = Terminal("una cena italiana baja en carbohidratos", "exit")
    cli.main(
        ["--data-dir", str(paths.data_dir)],
        models=Models(orchestrator=orchestrator, search=search, translator=translator),
        read=terminal.read,
        write=terminal.write,
    )
    printed = terminal.printed
    request = printed.index("you> una cena italiana baja en carbohidratos")
    reply = printed[request + 2]
    assert reply.startswith("\ntastyai> ¡Buena elección para la cena!") and reply.endswith("¿Cuál te gustaría?")
    assert "kcal y" in reply and "g de carbohidratos por porción" in reply and "per serving" not in reply
    assert len(translator.calls) == 1 and orchestrator.replies == []  # the third model translated
    # 7.2: what the command prints itself is in English (design D11)
    assert printed[0] == cli.STARTING and render.GREETING in printed[1]
    assert printed[request + 1] == cli.SEARCHING_LINE == "Searching recipes..."
    assert not server_running(paths)


def test_models_without_a_translator_use_the_orchestrator_model():
    """`Models` built without a third model, as before this change: the orchestrator's model translates."""
    assert Models(orchestrator=scripted(), search=scripted()).translator is None


@pytest.mark.slow
def test_end_of_input_ends_the_conversation(small_index):
    paths = small_index["child"]
    terminal = Terminal()  # nothing typed: end of input straight away
    cli.main(["--data-dir", str(paths.data_dir)], models=chat_models(), read=terminal.read, write=terminal.write)
    assert not server_running(paths)
    assert terminal.printed[0] == cli.STARTING


def test_quit_is_an_end_word():
    assert {"exit", "quit"} == cli.END_WORDS


# ---------------------------------------------------------------- 12.2 Search index missing


def test_search_index_missing(tmp_path):
    env = {**os.environ, S.API_KEY_VAR: "not-a-real-key"}
    done = subprocess.run(
        [sys.executable, "-m", "tastyai.agents.cli", "--data-dir", str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60, input="hello\n",
    )
    assert done.returncode == cli.EXIT_NOT_READY == 2
    assert "tastyai-data run all" in done.stderr and "not found" in done.stderr
    assert "tastyai>" not in done.stdout


def test_the_api_key_is_checked_before_the_index(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != S.API_KEY_VAR}
    done = subprocess.run(
        [sys.executable, "-m", "tastyai.agents.cli", "--data-dir", str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 2 and S.API_KEY_VAR in done.stderr and "tastyai-data" not in done.stderr


# ---------------------------------------------------------------- add-recipe-image 6.x: the image of a chosen recipe


def first_shown(**more):
    return lambda messages: understand("present", chosen_id=latest(messages)[0], **more)


def image_chat(paths, service, typed, options=(), choices=1):
    """A conversation where the person asks for suggestions and then chooses the first one, `choices` times."""
    import shutil

    from tests.images import KEY

    shutil.rmtree(paths.images, ignore_errors=True)  # no image left by another test
    orchestrator = scripted(
        understand("search", description="low-carb italian dinner", low_carb=True),
        reply_text("Low-carb Italian, coming up.", "Which one would you like?"),
        *[first_shown() for _ in range(choices)],
    )
    search = scripted(call("search_recipes", query="low-carb italian dinner", low_carb=True), submit_found(3))
    terminal, opened = Terminal("a low-carb italian dinner", *typed, "exit"), []
    cli.main(
        ["--data-dir", str(paths.data_dir), *options],
        models=Models(orchestrator=orchestrator, search=search),
        read=terminal.read,
        write=terminal.write,
        illustrator=cli.make_illustrator(paths, terminal.write, key=KEY, model="test/image-model", transport=service.transport),
        open_file=opened.append,
    )
    return terminal.printed, opened


@pytest.mark.slow
def test_the_image_of_a_chosen_recipe(small_index):
    """Scenario "The image of a chosen recipe" (6.1, 6.2), the progress line (6.4) and the server stopped (6.7)."""
    from tastyai.agents import image
    from tests.images import Service

    paths, service = small_index["child"], Service()
    printed, opened = image_chat(paths, service, ["the first one", "the first one again"], choices=2)

    first = printed.index("you> the first one")
    assert printed[first + 1] == cli.GENERATING_LINE == "Generating an image of the dish..."
    assert printed[first + 2].startswith("\ntastyai> ") and "Ingredients:" in printed[first + 2] and "Directions:" in printed[first + 2]
    line = printed[first + 3]
    assert line.startswith("Image of the dish: ") and line.endswith(".png")
    stored = line.removeprefix("Image of the dish: ")
    assert stored.startswith(str(paths.images)) and image.accepted(open(stored, "rb").read())

    # The same recipe again: the stored image, so nothing to wait for and no request.
    again = printed.index("you> the first one again")
    assert "Ingredients:" in printed[again + 1] and printed[again + 2] == line
    assert printed.count(cli.GENERATING_LINE) == 1 and len(service.requests) == 1

    assert not any("mage" in entry for entry in printed[:first])  # suggestions: no line about an image
    assert opened == []  # nothing is opened without the option
    assert not server_running(paths)


@pytest.mark.slow
def test_no_image(small_index):
    """Scenario "No image" (6.3): the recipe, then a line saying so. Nothing is opened."""
    from tests.images import Service, error

    paths = small_index["child"]
    service = Service(error(402, "Insufficient credits"))
    printed, opened = image_chat(paths, service, ["the first one"], options=["--open-images"])
    choice = printed.index("you> the first one")
    assert printed[choice + 1] == cli.GENERATING_LINE
    assert "Ingredients:" in printed[choice + 2] and "Directions:" in printed[choice + 2]
    assert printed[choice + 3] == cli.NO_IMAGE_LINE == "No image could be generated for this recipe."
    assert opened == [] and len(service.requests) == 1
    assert not server_running(paths)


@pytest.mark.slow
def test_opening_the_image(small_index):
    """Scenario "Opening the image" (6.6), with a stand-in for the viewer."""
    from tests.images import Service

    paths = small_index["child"]
    printed, opened = image_chat(paths, Service(), ["the first one"], options=["--open-images"])
    line = next(entry for entry in printed if entry.startswith("Image of the dish: "))
    assert opened == [line.removeprefix("Image of the dish: ")]


@pytest.mark.slow
def test_run_without_images(small_index):
    """Scenario "Run without images" (6.5): the recipe, no line about an image, no request."""
    from tests.images import Service

    paths, service = small_index["child"], Service()
    printed, opened = image_chat(paths, service, ["the first one"], options=["--no-images", "--open-images"])
    choice = printed.index("you> the first one")
    assert "Ingredients:" in printed[choice + 1] and "Directions:" in printed[choice + 1]
    assert printed[choice + 2] == "you> exit"
    assert not any(entry.startswith(("Image of the dish", "No image", "Generating")) for entry in printed)
    assert service.requests == [] and opened == []


def test_a_test_never_reaches_the_real_image_service(monkeypatch):
    """Models given by the caller: no image function is made, whatever key the environment holds."""
    made = []
    monkeypatch.setattr(cli, "make_illustrator", lambda *a, **k: made.append(a))
    with pytest.raises(SystemExit):  # no index in this folder: the command stops before any conversation
        cli.main(["--data-dir", "/nowhere"], models=chat_models(), read=lambda _: "exit", write=lambda _: None)
    assert made == []  # and no image function was made before that


def test_the_viewer_of_the_system(monkeypatch):
    started = []
    monkeypatch.setattr(cli.subprocess, "Popen", lambda command, **_: started.append(command))
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    cli.open_with_viewer("/images/dish.png")
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli.os, "name", "posix")
    cli.open_with_viewer("/images/dish.png")
    assert started == [["open", "/images/dish.png"], ["xdg-open", "/images/dish.png"]]

    def missing(command, **_):
        raise FileNotFoundError("no viewer")

    monkeypatch.setattr(cli.subprocess, "Popen", missing)
    cli.open_with_viewer("/images/dish.png")  # no viewer on this machine: the conversation goes on


def test_the_command_makes_the_image_function_with_the_models(monkeypatch, tmp_path):
    """6.1: a real start makes the image function from the key, the image model and the image folder."""
    from tastyai.agents.image import Illustrator

    monkeypatch.setenv(S.API_KEY_VAR, "test-key-not-real")
    monkeypatch.setenv(S.IMAGE_MODEL_VAR, "some/image-model")
    printed = []
    made = cli.make_illustrator(S.Paths(tmp_path), printed.append)
    assert isinstance(made, Illustrator) and made.folder == tmp_path / "images" and made.model == "some/image-model"
    made.on_request()
    assert printed == [cli.GENERATING_LINE]

    asked = []
    monkeypatch.setattr(cli, "make_models", chat_models)
    monkeypatch.setattr(cli, "make_illustrator", lambda paths, write: asked.append(paths.images))
    with pytest.raises(SystemExit):  # no index in this folder
        cli.main(["--data-dir", str(tmp_path)], read=lambda _: "exit", write=lambda _: None)
    assert asked == [tmp_path / "images"]


# ================================================================ memory across sessions (add-session-memory 10.x)

VEGETARIAN = "- Diet: vegetarian"


def stating_a_restriction():
    return Models(
        orchestrator=scripted(understand("answer", reply="Noted, vegetarian it is.", vegetarian=True)), search=scripted()
    )


def run_once(paths, typed, models=None, options=()):
    """One run of the command on the data folder; returns what it printed."""
    terminal = Terminal(*typed)
    cli.main(
        ["--data-dir", str(paths.data_dir), *options],
        models=models or Models(orchestrator=scripted(), search=scripted()),
        read=terminal.read,
        write=terminal.write,
    )
    return terminal.printed


@pytest.mark.slow
def test_a_returning_person(small_index):
    """Scenario "A returning person" (10.1, 10.5): the welcome is printed in place of the greeting."""
    paths = small_index["child"]
    first = run_once(paths, ["I'm vegetarian", "exit"], stating_a_restriction(), ["--user", "ana"])
    assert render.GREETING in first[1] and "Welcome back" not in first[1]
    second = run_once(paths, ["exit"], options=["--user", "Ana"])  # upper and lower case are one person
    assert second[0] == cli.STARTING and second[1].startswith(f"\n{render.WELCOME_BACK}")
    assert VEGETARIAN in second[1] and second[1].endswith(cli.HOW_TO_END) and render.GREETING not in second[1]


@pytest.mark.slow
def test_no_name_given(small_index):
    """Scenario "No name given": everyone without a name is one person."""
    paths = small_index["child"]
    run_once(paths, ["I'm vegetarian", "exit"], stating_a_restriction())
    assert MemoryStore(paths.memory).read(S.MEMORY_DEFAULT_USER).vegetarian
    assert VEGETARIAN in run_once(paths, ["exit"])[1]


@pytest.mark.slow
def test_two_names(small_index):
    """Scenario "Two names"."""
    paths = small_index["child"]
    run_once(paths, ["I'm vegetarian", "exit"], stating_a_restriction(), ["--user", "ana"])
    bruno = run_once(paths, ["exit"], options=["--user", "bruno"])
    assert render.GREETING in bruno[1] and "vegetarian" not in bruno[1]


@pytest.mark.parametrize("name", ["../ana", "ana maria", "a" * 41])
def test_a_name_that_is_not_accepted(name, tmp_path, capsys):
    """Scenario "A name that is not accepted": the command stops before it reads or starts anything."""
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--data-dir", str(tmp_path), "--user", name], models=chat_models(), read=lambda _: "exit", write=lambda _: None)
    assert stopped.value.code == 2
    assert "letters, digits, hyphens and underscores, at most 40 characters" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.slow
def test_run_without_memory(small_index):
    """Scenario "Run without memory": nothing is written, and nothing that is there is read."""
    paths = small_index["child"]
    printed = run_once(paths, ["I'm vegetarian", "exit"], stating_a_restriction(), ["--no-memory"])
    assert render.GREETING in printed[1] and not paths.memory.exists() and not paths.memory.parent.exists()

    MemoryStore(paths.memory).save(S.MEMORY_DEFAULT_USER, {"dairy_free": True})
    before = paths.memory.read_bytes()
    printed = run_once(paths, ["I'm vegetarian", "exit"], stating_a_restriction(), ["--no-memory"])
    assert render.GREETING in printed[1] and "Welcome back" not in printed[1]
    assert paths.memory.read_bytes() == before


def test_deleting_the_memory(tmp_path, monkeypatch):
    """Scenario "Deleting the memory": no API key, no search index, no recipe tools, no conversation."""
    paths = S.Paths(tmp_path)
    store = MemoryStore(paths.memory)
    store.save("ana", {"vegetarian": True, "chosen": {"id": "r1", "title": "Bean Chili"}, "session": {"session_id": "s1"}})
    store.save("bruno", {"dairy_free": True})

    def never(*_, **__):
        raise AssertionError("the command started something it does not need")

    for name in ("make_models", "make_illustrator", "open_recipe_tools", "chat"):
        monkeypatch.setattr(cli, name, never)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert not paths.qdrant.exists()  # the command would stop here if it went on to a conversation
    printed = []
    cli.main(["--data-dir", str(tmp_path), "--user", "ana", "--forget"], read=never, write=printed.append)
    assert printed == ['Deleted everything that was remembered for "ana".']
    assert not store.read("ana").has_something and store.read("bruno").dairy_free

    cli.main(["--data-dir", str(tmp_path), "--user", "ana", "--forget"], read=never, write=printed.append)
    assert printed[-1] == 'Nothing is remembered for "ana".'


def test_deleting_with_no_memory_file_creates_none(tmp_path):
    printed = []
    cli.main(["--data-dir", str(tmp_path), "--forget"], write=printed.append)
    assert printed == ['Nothing is remembered for "default".'] and list(tmp_path.iterdir()) == []


def test_a_memory_that_cannot_be_deleted(tmp_path, capsys):
    paths = S.Paths(tmp_path)
    paths.memory.parent.mkdir(parents=True)
    paths.memory.write_bytes(b"not a memory file " * 50)
    printed = []
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--data-dir", str(tmp_path), "--user", "ana", "--forget"], write=printed.append)
    assert stopped.value.code == cli.EXIT_MEMORY and "could not be deleted (unreadable)" in printed[0]
    assert paths.memory.read_bytes() == b"not a memory file " * 50
