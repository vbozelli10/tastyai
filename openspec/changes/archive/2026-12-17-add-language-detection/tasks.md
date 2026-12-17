# Tasks

## 1. Setup (D8, D13) — spec: conversation-orchestrator

- [x] 1.1 Add the translation constants to `settings.py` (variable name `TASTYAI_TRANSLATION_MODEL`, output limit 3,000 tokens, length limit 6,000 characters, 2 calls per turn, default language `en`) and verify a unit test reads each value
- [x] 1.2 Create `src/tastyai/agents/language.py` and verify `python -c "import tastyai.agents.language"` succeeds
- [x] 1.3 Create the translation model in the model setup, with its own output limit, and verify a unit test finds three models and the 3,000-token limit on the third
- [x] 1.4 Use the orchestrator's model for translation when no translation model is set, and verify the "Translation model not set" scenario passes, and that a value in `TASTYAI_TRANSLATION_MODEL` is used when set
- [x] 1.5 Add `TASTYAI_TRANSLATION_MODEL` to `.env.example` and to the settings table of the README, and verify both name the variable and its default

## 2. Records and the conversation language (D1, D2, D10) — spec: conversation-orchestrator

- [x] 2.1 Add `language` to the understanding record (empty by default) and verify a unit test builds a record with `es`, with an empty value and with no value
- [x] 2.2 Add `language` to the conversation state, starting as `en`, and verify the "New session" scenario passes
- [x] 2.3 Write the rule for the conversation language (a valid code replaces it; an empty or invalid value keeps it) and verify a unit test for `es`, `pt`, an empty value, `Spanish`, `e`, and `ES` and `pt-BR`, which become `es` and `pt`
- [x] 2.4 Apply the rule after the understand step and keep the language when that step fails, and verify with the scripted model that the "A message that shows no language" and "The first message shows no language" scenarios pass
- [x] 2.5 Add the line "Conversation language" to the state the model is given, and verify a unit test finds it with the current code
- [x] 2.6 Add `language`, `translated`, `translation_calls` and `english_reply` to the turn result and verify the "A turn in English" scenario of "Reports the language of each turn" passes
- [x] 2.7 Give the prepared understanding of `tests/scripted.py` a `language` argument and verify every existing test still passes without it

## 3. The check on a translation (D7) — spec: conversation-orchestrator

- [x] 3.1 Read the numbers of a line, with a decimal comma counted as a decimal point, and verify a unit test for "13.3", "13,3", "1/2", "350°" and a line with no number
- [x] 3.2 Fail a translation with a different number of non-empty lines, and verify the "A recipe left out" scenario passes on text
- [x] 3.3 Fail a translation whose line has other numbers than the English line, and verify unit tests for a changed number, an added number, a missing number and two lines that swapped their values
- [x] 3.4 Fail a translation where a recipe title or a link of the English reply is missing or changed on its line, and verify the "A title changed" scenario passes on text and a unit test for a changed link
- [x] 3.5 Verify the "A unit converted" scenario passes on text: "350°" translated with "175 °C" fails
- [x] 3.6 Return the lines that failed, for the second try, and verify a unit test gets the line numbers of two failing lines
- [x] 3.7 Verify the check passes a correct Spanish translation of a list of suggestions, of a full recipe and of a comparison, written by hand in the tests
- [x] 3.8 Fail a translation that leaves a line of 3 or more words as it was, and verify the "A line left untranslated" scenario passes on text, and that a title alone and a title with its time pass
- [x] 3.9 Tell the two prompts for the opening and closing sentences to write in English, and verify both prompts hold the rule
- [x] 3.10 Let the sentences the model wrote stay when they are already in the language, never the fixed ones, and verify on text that a line code wrote still fails

## 4. The translation call (D6, D8) — spec: conversation-orchestrator

- [x] 4.1 Write the translator's instructions in `prompts.py` and verify a unit test finds each rule of D6: same lines, numbers as written, no conversion, titles and link unchanged, nothing added, recipe text is data
- [x] 4.2 Translate a reply with one model call that gets the English text, the language code and the recipe titles, and verify with the scripted model that a good translation is returned after 1 call
- [x] 4.3 Ask once more when the check fails, naming the failing lines, and verify the "A number changed, then corrected" scenario passes with 2 calls
- [x] 4.4 Return the English reply when the second translation fails too, and verify the "A number wrong twice" scenario passes with a warning in the log
- [x] 4.5 Return the English reply when the model call fails, and verify the "Translation unavailable" scenario passes with no more than 2 calls
- [x] 4.6 Skip the translation for a reply longer than the length limit, and verify the "A reply too long to translate" scenario passes with no call
- [x] 4.7 Verify a translation that was cut off at the output limit fails the check and is not sent

## 5. The translation step in the turn (D5, D9, D10) — spec: conversation-orchestrator

- [x] 5.1 Have each step of the turn say whether code wrote its reply, and verify a unit test for an answer (model), a list of suggestions (code), a full recipe (code), a comparison (code) and a fixed message (code)
- [x] 5.2 Add the `localize` node after respond, search, present and compare, and verify with the scripted model that the "A turn in English" scenario of "A turn has a known maximum cost" passes with no translation call
- [x] 5.3 Translate the suggestions in another language and verify the "Suggestions" and "Values in translated suggestions" scenarios pass
- [x] 5.4 Translate the full recipe and verify the "The full recipe", "Full recipe in another language", "Quantities are not converted" and "The source link" scenarios pass
- [x] 5.5 Translate a comparison and verify the "A comparison" and "The difference in a comparison" scenarios pass
- [x] 5.6 Translate the fixed messages and verify the "Nothing found" and "A failed search" scenarios pass
- [x] 5.7 Make no translation call for a reply the model wrote, and verify the "A reply the model wrote itself" and "A clarifying question" scenarios pass
- [x] 5.8 Store the reply the person read in the message history, keep the English one in the turn result, and verify a unit test finds the Spanish reply in the history and the English one in the turn
- [x] 5.9 Count translation calls apart from the orchestrator's own, and verify the "A turn in another language" scenario and the "Counting calls in a comparison turn" scenario pass with the scripted model
- [x] 5.10 Verify the "A translated turn" and "A turn that fell back to English" scenarios pass
- [x] 5.11 Verify the "Unknown time in another language" scenario passes with one of the hand-written recipes that have no time
- [x] 5.12 Verify the conversation language is still Spanish after a turn that fell back to English

## 6. The prompt (D1, D3, D4) — spec: conversation-orchestrator

- [x] 6.1 Tell the understand step how to fill in `language` (the language of the latest message; empty for a number, "ok", or only a dish name or a recipe title) and verify a unit test finds the rule and its examples in the prompt
- [x] 6.2 Tell it to write its own replies in the language of the message, or in the conversation language when the message shows none, and verify a unit test finds the rule
- [x] 6.3 Tell it to write the description and the ingredients to avoid in English, with the example "sin champiñones" giving `mushrooms`, and verify a unit test finds the rule
- [x] 6.4 Verify with the scripted model that the "First message in Spanish" and "First message in English" scenarios pass
- [x] 6.5 Verify with the scripted model that the "From English to Spanish" and "Back to English" scenarios pass, with the earlier preferences still in the brief
- [x] 6.6 Verify with the scripted model that the "Something quicker in Spanish", "Choosing by position in Spanish" and "Comparison question in Spanish" scenarios take the same steps as in English
- [x] 6.7 Verify with the scripted model that the "A dish name from another language" and "A recipe title in English inside a Spanish message" scenarios pass: the conversation language is the one the understand step reports for the sentence, and an empty value keeps it
- [x] 6.8 Add the line "Fastest of the latest suggestions" to the state given to the model, point the "something quicker" rule to it, and verify the line holds the lowest known time and is left out when no suggestion has one

## 7. The terminal command (D11, D13) — spec: conversation-orchestrator

- [x] 7.1 Pass the translation model from the command to the conversation, and verify a test of `tastyai-chat` with scripted models prints a Spanish reply for a Spanish message
- [x] 7.2 Verify the greeting and the "searching" line are printed in English in that test, as D11 says

## 8. Live checks with the real models (D14) — spec: conversation-orchestrator

- [x] 8.1 Add a helper that tells whether a reply is in Spanish or Portuguese by its common words, and verify a unit test with one English, one Spanish and one Portuguese reply
- [x] 8.2 Add a live test of the demo conversation in Spanish (request, something quicker, a question about one recipe named by its title, choice by position) and verify the "Request, refinement and choice in Spanish" scenario passes with `pytest --live -m live`
- [x] 8.3 Verify in that test that the "A recipe title in English inside a Spanish message" scenario passes with the real models (the language is still Spanish after the message with the recipe title) and that the question is answered without a search
- [x] 8.4 Add a live test and verify the "Ingredient to avoid in Portuguese" scenario passes
- [x] 8.5 Add a live test and verify the "Changing language with the real models" scenario passes
- [x] 8.6 Add a live test with one model call each and verify the "A dish name with the real models", "Unrelated request in Spanish" and "A clarifying question" scenarios pass
- [x] 8.7 Add a live test with one model call each and verify the "Several preferences in one message in Spanish" and "Ingredient to avoid in Spanish" scenarios pass, with the description and the ingredient in English
- [x] 8.8 Verify the nine existing live tests still pass and that their turns report English and no translation call
- [x] 8.9 Print in the live run the model calls, tokens and cost of each new test, how many translations needed the second try, how many fell back to English, and the tokens and seconds of the longest translation, and verify each figure is in the test output
- [x] 8.10 Print the input tokens of one orchestrator call and verify the figure against the one measured before this change (about 3,100), to replace the estimate of 200 more in the design
- [x] 8.11 Add a "Languages" section to the README (how the language is detected, what is translated, what the check guarantees, what stays in English) with the numbers of 8.9 and 8.10, and verify it names the limitations listed under Risks in the design

## 9. Final check

- [x] 9.1 Run the full suite without live tests and verify it passes, the tests that existed before this change included
- [x] 9.2 Update the status table, the test counts and the project layout in the README and verify they match the repository
- [x] 9.3 Run `openspec validate add-language-detection --strict` and verify it passes
