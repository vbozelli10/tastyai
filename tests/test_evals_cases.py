"""The evaluation cases (add-evaluation-suite, tasks 2.x; spec conversation-evaluation)."""

from __future__ import annotations

import copy

import pytest

from tastyai.evals.cases import CASES_FILE, Case, CasesError, Constraints, load_cases, parse_cases, select


def _case(**over):
    case = {
        "id": "demo-x",
        "language": "en",
        "about": "a test",
        "sessions": [{"messages": [{"say": "hello", "expect": {"action": "answer"}}]}],
    }
    case.update(over)
    return case


# ---------------------------------------------------------------- records (2.1)


def test_a_case_with_a_mistake_names_the_case_and_the_field():
    """Scenario: A case with a mistake."""
    bad = _case(sessions=[{"messages": [{"say": "hi"}, {"say": "x", "expect": {"action": "dance"}}]}])
    with pytest.raises(CasesError) as e:
        parse_cases([bad])
    assert "case demo-x" in str(e.value)
    assert "sessions[1].messages[2].expect.action" in str(e.value)


def test_two_cases_with_one_id():
    """Scenario: Two cases with one id."""
    with pytest.raises(CasesError, match="demo-x.*two cases have this id"):
        parse_cases([_case(), _case()])


@pytest.mark.parametrize(
    "change, field",
    [
        ({"colour": "red"}, "colour"),  # an unknown key
        ({"language": "fr"}, "language"),
        ({"id": "Demo X"}, "(the case)"),
        ({"sessions": []}, "sessions"),
        ({"sessions": [{"messages": [{"say": "x", "expect": {"chosen": 0}}]}]}, "expect.chosen"),
        ({"sessions": [{"messages": [{"say": "x", "expect": {"compared": [1]}}]}]}, "expect"),
        ({"sessions": [{"messages": [{"say": "x", "expect": {"recipes": {"min": 4, "max": 2}}}]}]}, "recipes"),
        ({"sessions": [{"messages": [{"say": "x", "states": {"diet": ["vegan"]}}]}]}, "states.diet"),
        ({"sessions": [{"messages": [{"say": "x", "skip_judge": ["taste"]}]}]}, "skip_judge"),
        ({"sessions": [{"messages": [{"say": "x", "expect": {"question": True, "action": "search"}}]}]}, "expect"),
    ],
)
def test_each_kind_of_mistake_is_refused(change, field):
    with pytest.raises(CasesError) as e:
        parse_cases([_case(**change)])
    assert field in str(e.value)


def test_a_case_without_an_id_is_named_by_its_number():
    bad = _case()
    del bad["id"]
    with pytest.raises(CasesError, match="case number 2"):
        parse_cases([_case(), bad])


def test_constraints_accumulate_and_can_be_taken_back():
    case = Case.model_validate(
        _case(
            person={"diet": ["low_carb"]},
            sessions=[
                {"messages": [{"say": "a", "states": {"avoid": ["onion"]}}, {"say": "b", "states": {"max_minutes": 30}}]},
                {"messages": [{"say": "c", "drops": {"diet": ["low_carb"], "avoid": ["onion"]}}]},
            ],
        )
    )
    assert case.constraints_at(1) == Constraints(diet=("low_carb",), avoid=("onion",))
    assert case.constraints_at(2) == Constraints(diet=("low_carb",), avoid=("onion",), max_minutes=30)
    assert case.constraints_at(3) == Constraints(max_minutes=30)
    assert [(s, n) for s, n, _ in case.messages()] == [(1, 1), (1, 2), (2, 3)]


# ---------------------------------------------------------------- the file (2.2)


def test_a_file_that_is_not_yaml(tmp_path):
    path = tmp_path / "cases.yaml"
    path.write_text("- id: [unclosed\n")
    with pytest.raises(CasesError, match="not valid YAML"):
        load_cases(path)


def test_a_file_that_is_missing(tmp_path):
    with pytest.raises(CasesError, match="missing"):
        load_cases(tmp_path / "none.yaml")


def test_a_broken_copy_of_the_real_file_is_refused(tmp_path):
    import yaml

    raw = yaml.safe_load(CASES_FILE.read_text())
    broken = copy.deepcopy(raw)
    broken[3]["sessions"][0]["messages"][1]["expect"]["action"] = "cook"
    path = tmp_path / "cases.yaml"
    path.write_text(yaml.safe_dump(broken, allow_unicode=True))
    with pytest.raises(CasesError, match=f"case {raw[3]['id']}: sessions\\[1\\].messages\\[2\\].expect.action"):
        load_cases(path)


def test_select_keeps_the_order_and_names_an_unknown_id():
    cases = parse_cases([_case(id="a"), _case(id="b"), _case(id="c")])
    assert [c.id for c in select(cases, ["c", "a"])] == ["a", "c"]
    assert select(cases, None) == cases
    with pytest.raises(CasesError, match="no case has the id zz"):
        select(cases, ["a", "zz"])


# ---------------------------------------------------------------- the real cases (2.3)


@pytest.fixture(scope="module")
def cases():
    return load_cases()


def test_every_case_of_the_file_is_valid(cases):
    assert len(cases) == 20
    assert 45 <= sum(c.turns for c in cases) <= 65


def test_the_demo_conversation_is_a_case(cases):
    """Scenario: The demo conversation is a case."""
    demo = next(c for c in cases if c.id == "demo-es")
    assert demo.language == "es" and demo.image
    expected = [m.expect for _, _, m in demo.messages()]
    assert [e.action for e in expected] == ["search", "search", "compare", "present"]
    assert expected[1].quicker
    assert demo.constraints_at(1).diet == ("low_carb",)
    assert "italiana" in demo.sessions[0].messages[0].say


def test_three_languages(cases):
    """Scenario: Three languages."""
    assert {c.language for c in cases} == {"en", "es", "pt"}


def test_only_two_cases_ask_for_an_image(cases):
    assert sorted(c.id for c in cases if c.image) == ["demo-es", "image-en"]


def test_the_cases_cover_what_the_design_lists(cases):
    actions = {m.expect.action for c in cases for _, _, m in c.messages()}
    assert {"search", "present", "compare", "answer", "memory", "decline"} <= actions
    assert any(m.expect.question for c in cases for _, _, m in c.messages())
    assert any(m.expect.remembers for c in cases for _, _, m in c.messages())
    assert any(m.expect.forgets for c in cases for _, _, m in c.messages())
    assert any(len(c.sessions) > 1 for c in cases)
