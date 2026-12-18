# Tasks

## 1. Setup (D1, D15) — spec: conversation-evaluation

- [x] 1.1 Declare `pyyaml>=6` in the dependencies of `pyproject.toml` and add the entry point `tastyai-eval = "tastyai.evals.cli:main"`, reinstall, and verify `tastyai-eval --help` runs and `pip check` reports no conflict
- [x] 1.2 Add the evaluation settings to `settings.py` (`TASTYAI_JUDGE_MODEL` and its default `openai/gpt-6-luna`, judge temperature 0 and 900 output tokens, cost cap $0.75, 600 catalog rows, 25 ids per search message, seed 42, calibration 14 of 16, a tenth missing, tolerances 10 points, 0.3 and 25%, 1,500 characters of earlier turns) and verify a unit test reads each value
- [x] 1.3 Add `TASTYAI_JUDGE_MODEL` to `.env.example` with an empty value and a comment, and verify the test of `.env.example` finds the name and no value
- [x] 1.4 Create the package `src/tastyai/evals/` and the folder `evals/`, and verify `python -c "import tastyai.evals"` succeeds without importing `langfuse` or `yaml` at import time

## 2. Cases (D1, D2) — spec: conversation-evaluation

- [x] 2.1 Write the records of a case, a session, a message (with what the person `states` and `drops`) and `expect`, refusing unknown keys, unknown actions, positions below 1 and duplicate ids, and verify the "A case with a mistake" and "Two cases with one id" scenarios pass as unit tests
- [x] 2.2 Read `evals/cases.yaml` into those records, with errors that name the case and the field, and verify a unit test on a broken copy of each kind
- [x] 2.3 Write the 20 cases of D2 in `evals/cases.yaml` and verify the "The demo conversation is a case" and "Three languages" scenarios pass on the real file, and that every case is valid

## 3. Evaluation catalog (D3) — spec: conversation-evaluation

- [x] 3.1 Build the evaluation catalog from a catalog and an index (25 best ids per search message with the case's filters, the extra ids, seeded distractors balanced by cuisine and meal type, at most 600, sorted by id) with the JSON beside it, and verify unit tests on the small test index: the size limit, the ids of each case are present, and the "Building the catalog twice" scenario
- [x] 3.2 Build the index of an evaluation catalog into `data/evals/index/<hash>/` and reuse it when it exists, and verify a test that the second call does not rebuild it
- [x] 3.3 Refuse to start a run when the evaluation catalog is missing, and verify the "The catalog is missing" scenario passes
- [x] 3.4 Run `tastyai-eval build-catalog` on the full index, and verify the file has at most 600 rows, holds every id a case names, and is rebuilt identical on a second run

## 4. Checks (D5, D6, D7) — spec: conversation-evaluation

- [x] 4.1 Write the result of a check (name, kind, passed or does not apply, reason) and the context of a turn (case, message, turn, recipes in the turn with their catalog rows, earlier searches of the session, the person's stated constraints at this message)
- [x] 4.2 Write `rule.from_catalog`, `rule.diet`, `rule.avoid` and `rule.max_minutes` reading what the person `states` and `drops`, and verify for each a unit test that passes, fails and does not apply, including the "A recipe that is not in the catalog", "A vegetarian request", "An ingredient to avoid" and "A time limit" scenarios
- [x] 4.3 Write `rule.full_recipe`, and verify the "The full recipe" scenario passes, with a translated reply whose ingredient lines stay as the catalog writes them
- [x] 4.4 Write `rule.numbers` for the units of the three languages, outside the lines of a presented recipe, and verify the "A number in a reply" scenario, a rounded value that passes, and "200 g of flour" in a direction that is not read
- [x] 4.5 Write `rule.limits` from the usage of the turn, and verify a turn over each limit fails
- [x] 4.6 Write the `expect` checks of D6 (action, question, recipes, quicker, compared, chosen, remembers, forgets), and verify for each a unit test both ways, including the "A vague request", "A search where a comparison was expected", "The recipe chosen" and "A remembered restriction" scenarios
- [x] 4.7 Write the language guess of D7 and `expect.language`, and verify on 30 replies of each language, built from sentences in the form of the assistant's replies (no real replies were kept from earlier live runs; 11.3 checks the real ones), that each is guessed right, that a Spanish reply with English titles is Spanish, a reply under 8 words does not apply, and the "A reply in Spanish" and "A reply left in English" scenarios pass
- [x] 4.8 Verify the "Every check fails when it should" scenario: one turn built to break each check fails that check, and every other check of that turn gives its expected result

## 5. Judge (D8, D9, D10) — spec: conversation-evaluation

- [x] 5.1 Write the four rubrics and the structured output of a judgement (for each criterion, reason then score 1–5), and verify a unit test that a score outside 1–5 or a missing reason is refused
- [x] 5.2 Write what the judge is shown (earlier turns cut to 1,500 characters, the message, the reply, the case's `about` and stated constraints, the catalog facts of the recipes in the turn) and verify a unit test that the assistant's prompts and the check results are never in it, and that the "A claim the recipe does not support" scenario shows the catalog time
- [x] 5.3 Pick the criteria of a turn by D9 and `skip_judge`, and verify the "A greeting" and "A comparison" scenarios pass
- [x] 5.4 Call the judge through `call_model` with the judge's own model and label `judge`, and verify with a scripted judge: a good answer, a retry after an invalid one, and a missing judgement after two failures; verify the "The judge cannot be reached" scenario passes
- [x] 5.5 Report when the judge shares the assistant's family, and verify the "Another family" scenario passes
- [x] 5.6 Write the 16 calibration examples of D10 in `evals/calibration.yaml`, two of each four good on another criterion, and verify the file is valid and each criterion has four
- [x] 5.7 Judge the calibration examples and decide whether the judge is trusted, and verify the "A calibrated judge", "A judge that disagrees" and "A bad reply scored high" scenarios pass with a scripted judge

## 6. Scores on the traces (D11) — spec: conversation-tracing

- [x] 6.1 Add `score` to the `Sink` protocol and to `Tracer`, keeping each score with the record of its turn, and verify the "Tracing is off" scenario passes with a `KeepingSink`
- [x] 6.2 Send scores from `LangfuseSink` with `create_score` on a trace or a session, and verify with the stand-in LangFuse server the "A score on a turn" and "A score on a session" scenarios, and that a boolean is sent as BOOLEAN
- [x] 6.3 Log a refused score once and never raise, and verify the "The service fails" scenario passes
- [x] 6.4 Make a tracer with the environment `evaluation` and the tags `eval`, `run:<id>`, `case:<id>`, and verify the "A trace of an evaluation" and "A trace of a person" scenarios pass against the stand-in server
- [x] 6.5 Verify the existing tracing tests still pass unchanged

## 7. Runner (D4, D14) — spec: conversation-evaluation

- [x] 7.1 Hold one case with an assistant, tools and a tracer given as arguments: a memory of its own, one conversation per session with the session ids of D4, an illustrator only when the case asks for an image, and verify with the scripted assistant the "A case of two sessions", "Cases do not share a memory" and "No image unless asked" scenarios
- [x] 7.2 Record a case that raises as failed with its reason, restart the tools when they stopped, and go on, and verify the "A case that breaks" scenario passes with stand-in tools that stop
- [x] 7.3 Run the checks and the judge of each turn and record every result as a score (D11 names), and the case's `case.passed` and `case.cost_usd` on each of its sessions, with the judge's calls traced as `judge` in the case's session; verify the "A failed check in the tracing service", "A judgement in the tracing service" and "Without tracing" scenarios with a `KeepingSink`
- [x] 7.4 Add up what the run spends and stop before a case at or over the cap, and verify the "The cap is reached" and "A lower cap" scenarios with stand-in turns of set cost
- [x] 7.5 Run the cases named and run without the judge, and verify the "Two cases", "Without the judge" and "An unknown case" scenarios pass

## 8. Report and baseline (D12, D13) — spec: conversation-evaluation

- [x] 8.1 Write `report.json` and `report.md` in `data/evals/runs/<run id>/`, and verify the "Reading a failure" and "The cost of a run" scenarios with a stand-in run
- [x] 8.2 Verify the "No key in the report" scenario: a run with every key set to a test value writes no key to the report or to its output
- [x] 8.3 Compare a run with a baseline over the cases of the run (D13's four conditions, the untrusted or too-missing judge left out, new cases not compared, flips listed), and verify the "No change", "A worse prompt", "A more expensive run", "Some cases" and "Flips are named" scenarios as a table-driven test
- [x] 8.4 Write the baseline only after a complete run with no failed rule, and verify the "Asked after a good run" and "Asked after a partial run" scenarios pass

## 9. Command (D15) — spec: conversation-evaluation

- [x] 9.1 Write `tastyai-eval run` with its options, its lines, its summary and its exit statuses, and verify the "A run that passes" and "A regression" scenarios with the scripted assistant and judge
- [x] 9.2 Check the model key and the cases before any call, and verify the "No model key" scenario exits with 2 and names the variable, and that a recipe server that cannot start exits with 3
- [x] 9.3 Write `tastyai-eval calibrate` and verify the "Calibrating alone" scenario passes
- [x] 9.4 Verify the "A run with stand-ins" scenario end to end: two cases, a scripted assistant, a scripted judge, stand-in tools, a report and a verdict, and no network request

## 10. Workflows (D16) — spec: conversation-evaluation

- [x] 10.1 Write `.github/workflows/tests.yml` (push and pull request, read-only permissions, no secret, CPU PyTorch, pip and Hugging Face caches, `pytest -q`), and verify a free test that reads it and checks the triggers and that it names no secret
- [x] 10.2 Write `.github/workflows/evaluation.yml` (`workflow_dispatch` with the three inputs, the concurrency group, the key check first, the run, the job summary, the artifact kept 30 days even on failure, `timeout-minutes: 30`), and verify a free test that checks its trigger, inputs, concurrency and secrets
- [x] 10.3 Verify the "A push", "A pull request from elsewhere", "Never on its own", "A missing secret" and "Started twice" scenarios against the two files in the same test
- [ ] 10.4 After the person pushes and adds the secrets, verify the tests workflow passes on GitHub and a run of the evaluation workflow started by hand keeps its report (needs the person: pushing and secrets are theirs)

## 11. Live (D14, D17) — spec: conversation-evaluation, conversation-tracing

- [x] 11.1 Write `tests/test_evals_live.py` (with `--live`): one case with the judge and tracing on, its scores read back from LangFuse with the right names and comments, and verify it passes
- [x] 11.2 Run `tastyai-eval calibrate` with the real judge and verify at least 14 of 16 land in their band; fix the rubric or the examples otherwise
- [x] 11.3 Run `tastyai-eval run` on every case with the real models and the judge, verify the "The first full run" scenario (no rule fails) and that the language guess agrees with the case on every real reply it guesses, and record the cost, time and scores in this design's D14 table
- [x] 11.4 Write the first baseline with `--write-baseline`, then run again and verify the second run is not a regression against it; record how far the two runs differ
- [x] 11.5 Make a known-bad change on a scratch copy (a prompt that drops the diet from the brief), run the affected cases and verify the run is a regression with the failing rule named; then undo it
- [x] 11.6 Open the run in LangFuse and verify the evaluation's traces are in the environment `evaluation`, each turn shows its check and judge scores with their comments, and each session its `case.passed`

## 12. Docs and final checks

- [x] 12.1 Add an "Evaluation" section to `README.md`: what is checked in code and by the judge, the cases, the evaluation catalog, the baseline and what counts as a regression, the command, the two workflows and the secrets to add, the measured cost, and how to run it on pull requests instead; update the status table and the rules table
- [x] 12.2 Run the full test suite without `--live` and verify every test passes, with the number of free tests reported
- [x] 12.3 Run `openspec validate add-evaluation-suite --strict` and verify it passes
