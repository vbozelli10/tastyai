# Design

## Context

See proposal.md for the three findings. The code that each one touches:

- **Translation.** `language.translate` asks for a translation, checks it with
  `language.problems`, asks once more with the failing lines named, and returns
  either a translation that passes every line or the English reply
  (`add-language-detection`, D6 to D8). `problems` already works line by line:
  it returns the position of each failing line. Only the decision is all or
  nothing.
- **Number of recipes.** `SearchBrief.wanted` (1 to 5, default 3) exists, and
  the search agent's prompt and `checks.build_result` already honour it.
  `records.build_brief` never sets it, and the understand record has no field
  for it.
- **Compare or search.** The understand prompt tells the two apart with one
  example each ("do you have an option with less carbs?" is a search, "which of
  these has the fewest carbs?" is a comparison).

The traces of the five fallbacks were read back from LangFuse and checked again
with `problems`: each translation failed on one line, or on two lines of 25,
and the second try returned the same text for those lines.

## Goals / Non-Goals

**Goals:**

- A translation that holds the facts on most of its lines is sent, and no line
  is sent with a fact that differs from the English line.
- The number of recipes a person asks for, from 1 to 5, is the number shown.
- A request for an ingredient after a list is a search.
- Each fix is measured with the evaluation suite against the current baseline.

**Non-Goals:**

- A looser number check. A translation that writes "metade" for "1/2" still
  fails that line (D2).
- Recognising number words per language in code ("half", "metade", "dos").
- More than 5 recipes in one reply.
- Changing the evaluation's cases, checks or tolerances.

## Decisions

### D1. The fallback works line by line, after the second try

After the second try, the translation with the fewest failing lines is kept
(the later one on a tie). When it has the same number of lines as the English
reply and at most a third of its lines fail (`TRANSLATION_MAX_ENGLISH_SHARE`,
1/3, rounded down, so a reply of 2 lines falls back whole), each failing line is
replaced by the English line and the reply is sent. Otherwise the English reply
is sent, as now.

- **Why after the second try, not the first:** the retry still fixes most
  failures (1 of the 20 translations measured in `add-language-detection` was
  fixed by it). Sending part of the first try would give up that chance.
- **Why a third:** the five failing replies had 1 or 2 failing lines out of 5 to
  25. A reply with more lines in English than that reads as an English reply
  with Spanish in it; the whole English reply is then clearer.
- **Why the failing line in English, not dropped:** a dropped ingredient or
  step makes the recipe wrong. The English line is the one the check compares
  with, so it holds the facts by construction.
- **A different number of lines** cannot be matched line by line: a merged or
  split line would put an English line next to the wrong translated one. That
  case falls back whole, as now.
- **A cut-off or empty translation** falls back whole, as now.
- **Alternative rejected: a third try for the failing lines only.** It costs a
  model call on every such turn, and the second try showed the model writes the
  same line again.
- **Alternative rejected: a translation per line.** One call per line multiplies
  the cost of a full recipe by 25.

`Translation` gains `english_lines: int`, the number of lines sent in English
in a translated reply (0 when every line passed, and when the whole reply is in
English). The turn reports it next to `translated` and `translation_calls`.

### D2. The number check stays as strict as it is

Every number of a line must be in its translation as many times as in the
English line (`Counter` equality). Two of the five failures would pass a looser
check: one that compares the numbers as a set ("de 1/2 taza en 1/2 taza") or
one that allows an added 1 ("1 paq. de 9 oz.").

- **Rejected: compare as a set.** "2 cups of flour and 2 tablespoons of sugar"
  translated as "2 tazas de harina y cucharadas de azúcar" loses a quantity and
  would pass. A lost quantity is a wrong recipe.
- **Rejected: allow an added 1.** "1 pkg." where the recipe has none is a fact
  the catalog does not have, and an added "1" can also be a wrong "1 hour".
- With D1, a line that fails costs that line, not the reply, so the strict
  check is cheap to keep.

### D3. A title or a link counts once per line

A line passes the keep check when it holds each title and link of its English
line at least once (before: at least as many times as the English line). A
title is kept so the person can find and choose the recipe; once per line does
that. The second "Mexican Magic", inside a description, is a sentence the
translation may change.

### D4. The translation prompt names the cases that failed

Three lines are added to `TRANSLATION_SYSTEM`:

- a fraction stays as written: 1/2 stays 1/2, never the word for half;
- never add a number the line does not have ("9 oz. pkg." does not become "1
  package of 9 oz.") and never write a number twice where the text has it once;
- a title to keep stays as written wherever it appears in a line.

`TRANSLATION_RETRY` names the numbers each failing line must hold, as now, and
adds that a number written as a word does not count. These lines are short, but
they change the prompt every translation uses; the language live tests and the
evaluation's Spanish and Portuguese cases run again (D7).

### D5. The number of recipes is part of the understanding, not of the preferences

`Understanding` gains `recipes_wanted: int | None`: "the number of recipes the
person asks to see in this message ("show me five" is 5), or empty". Code keeps
it between `MIN_RECIPES_WANTED` and `MAX_RECIPES_WANTED`: a value under 1 is
ignored, a value over 5 becomes 5 and is remembered as more than 5 for the
reply. `build_brief` takes it and sets `wanted`, default 3.

- **Why not a preference:** preferences last for the session and are saved for
  the next one in part. A number of recipes is about one list: "show me five
  breakfasts", then "something quicker?", is about the quickest, not five more.
  The next search shows 3 unless the person asks again.
- **Alternative rejected: the number in the description** ("five quick
  breakfasts"). The search agent reads `wanted`, and code trims the result to it;
  a number in the text is neither.
- **Alternative rejected: count in code** ("five", "5", "cinco"). It needs a
  list per language, which `add-language-detection` (D1) chose not to keep.

The model returns the field in the same understand call, so no call is added.
The field, its description and the examples of D7 add about 270 input tokens to
every understand call (measured: 4,202 for a greeting, against 3,932 before), about
$0.00003 a call.

### D6. The reply says when fewer were found or more were asked for

`render.suggestions_reply` gains the number asked for. Code adds one sentence
after the list:

- fewer found than asked: "I found 2 recipes that fit." (only when a number was
  asked for: with the default 3, a shorter list says nothing, as now);
- more than 5 asked for: "I show at most 5 recipes at a time."

Both are written by code in English and translated with the rest of the reply.
The opening and closing the model writes are not asked to mention it, so they
cannot get the number wrong.

### D7. "Something with X?" gets examples in the prompt

The understand prompt's paragraph on comparing or searching gains: "A message
that asks for recipes with an ingredient, a dish or a kind of food is a search,
even when a recipe shown already has it: "something with beef?", "anything with
pasta?", "¿algo con pollo?"". The orchestrator keeps the recipes shown out of the
brief as for every search. This is a prompt change only: no code can tell "is
there beef in the second one?" from "something with beef?" without the model.

### D8. Measured with the evaluation suite

The fix is done when, against the current baseline:

- the run has no failed rule and is not a regression;
- `quantity-en` shows 5 recipes in three runs out of three;
- the replies of `demo-es`, `demo-pt` and `choose-ordinal-es` pass
  `expect.language` in three runs out of three;
- `time-en`'s "Something with beef?" is a search in three runs out of three.

Three runs of those five cases with the judge cost about $0.10. Then one full
run writes the new baseline (about $0.13), which is committed with the change.

**Measured on 2026-12-18.** The three runs of the five cases (20261218T114207Z,
114454Z, 114728Z) cost $0.040, $0.037 and $0.038, and none is a regression:

- `quantity-en` showed 5 recipes in each run;
- every reply of `demo-es`, `demo-pt` and `choose-ordinal-es` passed
  `expect.language`; three translations failed their check twice, on one line
  each, and were sent with that line in English;
- "Something with beef?" was a search in each run.

Two runs missed `expect.compared` and `expect.chosen` in `demo-es`: "something
quicker" found one recipe, so "the first two" named a recipe from the first list.
The same happened before this change (run 20261218T020500Z); it is not a finding.

The full run (20261218T115144Z) cost $0.128 in 272 s: rules 165/165, expected
behaviour 139/141 (98.6%), judge means 4.77, 4.07, 4.96 and 4.60 (relevance,
faithfulness, language, conversation), not a regression. Its flips: the three
`expect.language` misses and the `quantity-en` miss of the old baseline now pass;
`forget-es` turn 3.3 ("¿Qué puedo cenar hoy?" after the person was forgotten)
asked a question instead of searching. The faithfulness reasons are about the
descriptions the model writes, and once about the line left in English. It
wrote `evals/baseline.json`.

### D9. Tests

- **Translation (scripted model):** a second try that fails on 1 line of 5 is
  sent with that line in English; 2 of 5 falls back whole; a different number of
  lines falls back whole; the attempt with fewer failing lines is kept; a title
  twice on a line passes once kept; `english_lines` is reported. The five lines
  that failed in the evaluation are test cases of `problems`, with their
  translations as LangFuse recorded them.
- **Number of recipes (scripted model):** `recipes_wanted` 5, 0, 12 and empty
  give a brief of 5, 3, 5 and 3; the next search gives 3; the reply with 2 of 5
  found and with 12 asked for has its sentence; with no number and 2 found it
  has none.
- **Live:** one understand check of "show me five quick breakfast ideas" (brief
  of 5) and one of "something with beef?" after a list (a search), about $0.002.

## Risks / Trade-offs

- [A reply in two languages] A translated recipe can have one direction in
  English. → It is correct and readable, which the English fallback was too; the
  report counts it, and the evaluation's language check still reads the reply
  as Spanish.
- [The model ignores the new prompt lines] It ignored "do not turn digits into a
  word" already. → D1 does not depend on it: the line is sent in English.
- [A new field the model fills wrongly] "Show me a few" could become 3 or 4, and
  "two people" a count of 2. → The field description asks for the number of
  recipes only; a wrong count changes the length of one list, which the person
  sees and can correct. The live check and `quantity-en` measure it.
- [The prompt change shifts another decision] → The 24 live tests and a full
  evaluation run against the baseline (D8).
- [Five recipes cost more] A list of 5 makes the search agent read more and the
  reply longer. → Only when asked for; `rule.limits` still checks the turn's
  calls.

## Migration Plan

No data changes. The new baseline is written by a full run after the fix and
committed with it; until then, a run compares with the old one and reports the
improvements as flips.
