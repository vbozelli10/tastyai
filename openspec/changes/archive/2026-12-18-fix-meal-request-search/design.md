# Design

## Context

The understand step chooses one of five actions for each message. Its prompt
describes `ask` as "the request is too vague to search (for example "I'm
hungry" with no preference stated)", and adds "If any preference or wish is
already known, prefer search." The spec gives two scenarios: "I'm hungry" asks,
"a vegetarian dinner in under 40 minutes" searches. Between them, a message that
names only a meal has no rule.

In the evaluation, `forget-es` turn 3.3 ("¿Qué puedo cenar hoy?", in a new
session after "forget me", so with no preference known) was a search in the
three full runs before `fix-evaluation-findings` and a question in every run
after it. Measured with the case alone, without the judge or tracing, and the
understand prompt patched in memory:

| Understand prompt | Turn 3.3 |
|---|---|
| As committed (7caff0e) | question, 6 of 6 |
| As before `fix-evaluation-findings` | question, 4 of 4 |
| As committed, without the `recipes_wanted` line | question, 4 of 4 |
| As committed, without the "something with beef?" examples | search, 4 of 4 |
| As committed, with the rule of D1 | search, 3 of 3 |

The prompt before the last change asks too, although it searched in the earlier
runs: the understand record also gained a field. No single line causes it; the
decision has no rule to stand on.

## Goals / Non-Goals

**Goals:**

- A message that names a meal, a dish or an ingredient is a search.
- "I'm hungry", "Something nice." and "Tengo hambre." still get one question.

**Non-Goals:**

- Deciding in code. Whether a message names a meal is a reading of language,
  which is the model's part.
- Changing the evaluation case. Its expectation is the behaviour wanted.

## Decisions

### D1. The rule for `ask` names what is enough to search

The `ask` line of the understand prompt becomes:

> ask: the request is too vague to search: it names no meal, dish or
> ingredient (for example "I'm hungry" or "something nice", with no preference
> stated). A message that names a meal or a dish is enough to search ("what
> should I make for lunch?", "una idea para el desayuno").

followed by the line's current text about one question and known preferences.

The examples are a lunch and a breakfast, in English and Spanish, and not the
evaluation's "¿Qué puedo cenar hoy?": a prompt that quotes its test passes the
test without showing the rule works. "Something nice." is the evaluation's
`vague-en` message; it is named because it was already the spec's kind of
example, a message with no meal.

*Alternative:* add only an example of a meal ("what's for dinner?" is search).
A rule says why, so it also covers "a breakfast idea" and "algo para picar".

Measured with this line patched in memory, three runs of `forget-es`,
`vague-en` and `vague-es`: turn 3.3 searched each time, and the two vague cases
asked their one question each time.

### D2. Measured with the evaluation suite

The fix is done when:

- `forget-es` passes in three runs of three, and `vague-en` and `vague-es` ask
  their question in three runs of three;
- a full run has no failed rule and is not a regression against the current
  baseline, and is written as the new baseline.

The three runs cost about $0.03 without the judge; the full run about $0.13.

**Measured on 2026-12-18.** The three runs of `forget-es`, `vague-en` and
`vague-es` without the judge (20261218T142818Z, 142903Z, 142945Z) cost $0.009
each: every case passed every expectation in each run. Turn 3.3 was a search;
"Something nice." and "Tengo hambre." got one question.

The full run (20261218T143032Z) cost $0.127 in 271 s: rules 170/170, expected
behaviour 141/141 (100%), judge means 4.82, 4.14, 4.94 and 4.71 (relevance,
faithfulness, language, conversation), not a regression. Its only flips are
`forget-es` turn 3.3's `expect.action` and `expect.lacks`, which now pass. Four
translations failed their first check; three passed the second, and one was
sent with 1 of 27 lines in English. It wrote `evals/baseline.json`.

The rule adds 60 input tokens to every understand call (4,262 for "hello",
against 4,202 before).

### D3. Tests

- The prompt's text: the rule and its two examples are in the understand
  prompt, and the evaluation's sentence is not.
- Live: "what can I make for dinner?" in a new conversation is a search whose
  brief names dinner; "I'm hungry" still asks (the existing live test).
- The scripted tests of `ask` and `search` stay as they are: they cover what
  code does with each action, not the model's choice.

## Risks / Trade-offs

- **A message such as "dinner?" now searches on very little.** That is the
  intent: the search shows three dinners, and the person narrows them down.
- **The prompt is still the only guard.** The evaluation cases `forget-es`,
  `vague-en` and `vague-es` are what show a later edit flipping it again.
