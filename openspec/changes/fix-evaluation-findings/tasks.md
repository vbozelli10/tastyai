# Tasks

## 1. Setup (D1)

- [x] 1.1 Add `TRANSLATION_MAX_ENGLISH_SHARE` (1/3) to `settings.py` with a comment pointing to D1, and verify a unit test reads it

## 2. The title check (D3) — spec: conversation-orchestrator

- [x] 2.1 Scenario "A title named twice on a line": `problems` passes the line "3. Mexican Magic - ... Mexican Magic skillet dinner" translated with the first title kept and the second translated, and still fails a line that drops the title
- [x] 2.2 Verify the existing title and link tests still pass: a translated title and a changed link still fail their line

## 3. The fallback line by line (D1, D2) — spec: conversation-orchestrator

- [x] 3.1 Scenario "A number wrong twice on one line": with the scripted model, two translations of a list of 3 that give 45 for 42 on one line are sent with that line in English and every other line translated
- [x] 3.2 Scenario "A fraction written as a word": the Portuguese line "despeje metade da mistura" recorded in the evaluation fails `problems`, and a 25-line recipe whose two translations fail only on it is sent with that direction in English
- [x] 3.3 Scenario "Many lines wrong": a 6-line reply whose two translations fail on 3 lines is sent in English
- [x] 3.4 Scenario "A number wrong twice": two translations wrong on every line send the English reply, with the catalog's values
- [x] 3.5 Scenario "A recipe left out": a translation with fewer lines than the English reply is never sent in part, also when the other try had the same lines but failed on more than a third
- [x] 3.6 The attempt with fewer failing lines is the one kept, and the later one on a tie: verify with two scripted translations failing on 2 and 1 lines in both orders
- [x] 3.7 A cut-off translation and an empty one still fall back whole: verify the existing tests pass
- [x] 3.8 Scenarios "A number changed, then corrected", "A unit converted", "A title changed", "A line left untranslated", "Translation unavailable" and "A reply too long to translate": verify the existing tests pass, updated where a failing line is now sent in English instead of the whole reply
- [x] 3.9 Verify the five lines that failed in the evaluation (read from `data/evals/runs/` traces) fail `problems` as recorded, and the replies they belong to are now sent translated with 1 or 2 lines in English

## 4. The translation prompt (D4) — spec: conversation-orchestrator

- [x] 4.1 Add the three lines on fractions, added numbers and titles to `TRANSLATION_SYSTEM`, and the line on numbers written as words to `TRANSLATION_RETRY`, and verify the prompt test finds each

## 5. The language report (D1) — spec: conversation-orchestrator

- [x] 5.1 Scenario "A turn translated but for one line": the turn reports `translated` and `english_lines` 1; verify in the turn result, the trace's turn record and `--metrics`
- [x] 5.2 Scenarios "A translated turn", "A turn that fell back to English" and "A turn in English": `english_lines` is 0 in each, and the existing tests pass
- [x] 5.3 The welcome of a returning person reports its translation the same way: verify with a welcome whose translation fails on one line

## 6. The number of recipes (D5, D6) — spec: conversation-orchestrator

- [x] 6.1 Add `recipes_wanted` to `Understanding` and its description to the understand prompt, and verify a scripted understanding of 5 is read
- [x] 6.2 Scenario "A number of recipes asked for": `recipes_wanted` 5 gives a brief that wants 5
- [x] 6.3 Scenarios "No number asked for" and "More than five asked for": empty and 0 give 3, and 12 gives 5
- [x] 6.4 Scenario "The number is not kept for the next search": a second search after one of 5 gives a brief that wants 3
- [x] 6.5 Scenario "Five asked for, five found": the reply names 5 recipes and the state lists 5 as shown
- [x] 6.6 Scenario "Five asked for, two found": the reply has "I found 2 recipes that fit."
- [x] 6.7 Scenario "Ten asked for": the reply has "I show at most 5 recipes at a time."
- [x] 6.8 Scenarios "Three recipes found" and "Fewer found when no number was asked for": no sentence on the number, and the existing tests pass
- [x] 6.9 Scenario "A number asked for in another language": a Spanish turn with `recipes_wanted` 4 wants 4, and its sentence on the number is translated with the reply

## 7. "Something with X?" (D7) — spec: conversation-orchestrator

- [x] 7.1 Add the examples to the understand prompt's paragraph on comparing or searching, and verify the prompt test finds them
- [x] 7.2 Scenarios "Asking for an ingredient after a list" and "Asking for a dish in Spanish": with a scripted search understanding after a list, the brief names beef and excludes the recipes shown

## 8. Live checks (D9)

- [x] 8.1 Add a live understand check: "show me five quick breakfast ideas" gives a search whose brief wants 5
- [x] 8.2 Add a live understand check: "something with beef?" after a list that holds a beef recipe gives a search
- [x] 8.3 Run the 24 earlier live tests and the 2 new ones with `--live -m live`, and record that they pass and what they cost

## 9. Measured with the evaluation (D8)

- [x] 9.1 Run the free suite and verify it passes, with the number of tests in the README
- [x] 9.2 Run `tastyai-eval run --cases quantity-en,demo-es,demo-pt,choose-ordinal-es,time-en` three times, and verify each run has no failed rule and is not a regression, `quantity-en` shows 5 recipes, the language checks of the three other-language cases pass, and "Something with beef?" is a search
- [x] 9.3 Run every case with `--write-baseline`, verify it is not a regression against the old baseline, and record its cost and scores under D8 in the design and in the README
- [x] 9.4 Update the README: the fallback line by line, the number of recipes asked for, the findings that are fixed, the new limitations if any

## Workflow follow-up

- Commit the implementation, then archive the change and commit the archive.
