# Proposal

## Why

The assistant answers in English whatever language the person writes in. The
assignment asks for the opposite: detect the person's language automatically
and hold the whole conversation in it.

Today a message in Spanish is understood, because the model reads Spanish,
but most of the reply is English:

- The list of suggestions, the full recipe, the comparisons and the messages
  about failures are written by code, from fixed English text.
- The recipes themselves (ingredients, directions, the reason a recipe fits)
  are English, because the dataset is.

There is also a risk that is easy to miss. An ingredient to avoid is checked
by comparing words with the recipe's ingredients, which are in English. If
the person writes "sin champiñones" and the word is kept in Spanish, a recipe
with mushrooms passes the check.

## What Changes

- Detect the language of each message, with no setting and no command:
  - The orchestrator's understanding step, which already reads every message,
    also says which language it is written in. No extra model call.
  - The conversation language is kept in the conversation state. It starts as
    English and follows the person when they change language.
  - A message that shows no language ("ok", "2", the name of a dish) leaves
    the conversation language as it was.
- Write every reply in the conversation language:
  - Replies the model writes itself (an answer, a question, declining) are
    written in that language directly.
  - Replies that code writes (suggestions, the full recipe, comparisons,
    messages about failures) are written in English as today, then
    translated in one last step of the turn.
- Keep the rule that the model writes sentences and code writes facts. After
  a translation, code checks that the facts are unchanged:
  - the same lines in the same order,
  - the same numbers on each line (times, nutrition, quantities,
    temperatures), with no unit converted,
  - the recipe titles and the source link exactly as in the catalog.
- Send the English reply when a translation fails that check twice, or when
  the translation cannot be made. A reply in the wrong language is a smaller
  failure than a reply with a wrong number.
- Keep the stated preferences in English whatever language the person
  writes in, so that a search and the check on ingredients to avoid work the
  same in every language.
- Add nothing to the cost of a conversation in English: no translation call
  is made, and no existing behaviour changes.
- Report the language of each turn and whether its reply was translated, so
  that tracing and the evaluation suite can use them later.

Out of scope for this change:

- An explicit request to answer in a language other than the one the person
  writes in ("answer me in French", written in English). The conversation
  follows the language of the messages.
- The lines the terminal command prints itself (the start-up line, the
  greeting before the first message, the "searching" line). They stay in
  English: the greeting is printed before any language is known.
- Translating recipe titles. They are shown as in the catalog.
- Searching the catalog in other languages. The search stays in English.
- Generating an image, memory across sessions, tracing and the evaluation
  suite.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `conversation-orchestrator`: gains requirements for detecting the
  language, replying in it, keeping recipe facts through a translation and
  falling back to English. Seven existing requirements change:
  - "Owns the conversation state": the state also holds the conversation
    language.
  - "Understands stated preferences": the preferences are kept in English.
  - "Recipe facts come from the tools": in another language, ingredients and
    directions are translations with the same amounts.
  - "A turn has a known maximum cost" and "A comparison costs less than a
    search": translation calls are counted, separately.
  - "Models are set in configuration": the translation model is a setting.
  - "Says when a recipe's time is not known": the wording is given in the
    conversation language.

`recipe-agent`, `recipes-mcp`, `recipe-search` and `recipe-catalog` do not
change: the search agent, the tools and the catalog keep working in English.

## Impact

- Changed code: the orchestrator (one new field in what the understanding
  step returns, one new step at the end of the turn), its records, its
  prompt, the model setup and the terminal command.
- New code: one module for the language rules, the translation and its
  check.
- New dependencies: none. Detection and translation use the model already
  in use, through OpenRouter.
- New setting: `TASTYAI_TRANSLATION_MODEL`, optional. Without it the
  orchestrator's model translates.
- Cost:
  - In English: nothing changes except a slightly longer prompt (an estimate
    of 200 input tokens per orchestrator call, to be measured).
  - In another language: at most 2 more model calls in a turn whose reply
    code wrote, usually 1. An estimate of $0.0003 for a full recipe, to be
    measured.
- Tests: scripted tests for the language rules, the translation step and
  its check, which cost nothing; live tests in Spanish and Portuguese.
- Later changes:
  - The recipe image can be generated from the English recipe, whatever the
    conversation language.
  - Memory across sessions can remember the language, so that a returning
    person is greeted in it.
  - The evaluation suite can judge whether a reply is in the right language
    and reads well, which code cannot check.
