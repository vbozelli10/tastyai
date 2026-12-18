# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **A turn already says what it did.** `Conversation.send` returns a `Turn`
  with the reply, the action (`respond`, `search`, `present`, `compare`,
  `memory`), the search brief and its result (the recipes shown, with their
  catalog values), the ids compared, the language after the message, the
  code-written English reply when the reply was translated, the image
  result, the memory report, the usage (model calls, tokens, cost, seconds)
  and the trace report with its trace id. Most checks need nothing more.
- **The test helpers already build an index from a small catalog.**
  `tests/conftest.py` writes a catalog Parquet file under a `Paths` and
  runs `index.run(paths)`; the recipes MCP server opens any `Paths` with
  `open_recipe_tools(paths)`. An evaluation catalog fits the same path.
- **The real catalog has 30,000 recipes (10.9 MB)** and its search index
  lives in `data/`, which git ignores. It exists only on this machine.
- **The embedding model `BAAI/bge-m3` is 2.1 GB.** Every search embeds the
  query with it, so a run in CI must download it once and keep it in the
  cache of the workflow.
- **The free tests:** 764 run without a key or the full dataset. 650 of
  them need no embedding model, and 114 (marked `slow`) load it to build
  the small test index.
- **Tracing (add-tracing):** each turn is a trace named `turn`, grouped by
  session id, sent to LangFuse Cloud when its keys are set. A `Sink`
  receives records as they open and close. `call_model` records every
  model call with tokens and cost.
- **LangFuse 5.3, read in the installed package on 2026-12-17:**
  - `Langfuse.create_score(name, value, session_id=, trace_id=,
    observation_id=, data_type="NUMERIC"|"BOOLEAN", comment=, metadata=)`
    records a score on a trace, an observation or a session.
  - A trace has an `environment`, set when the client is made, which the
    LangFuse pages can filter on.
  - `dataset.run_experiment(task=, evaluators=)` runs a task for each item
    of a dataset kept in LangFuse and records the results as one
    experiment.
- **Models on OpenRouter, read from its public model list on 2026-12-17:**
  the assistant uses `anthropic/claude-haiku-5.5` ($0.10 / $0.50 per
  million tokens in and out). `openai/gpt-6-luna` costs the same and
  supports structured output. The approved stack names it as the judge.
- **Packages:** `pyyaml` is installed (through another package) but not
  declared. No language detector is installed.
- **The repository is on GitHub** and has no workflow yet.

## Goals / Non-Goals

**Goals:**
- One command that answers "is the assistant worse than the baseline?"
  with an exit status, here and in CI.
- Checks in code wherever the answer is a fact; a judge only where it is a
  matter of reading.
- Every failure can be read: in the report, and step by step in LangFuse.
- A run has a known cost of a few cents and a hard cap.
- Everything but the real model calls is tested by the free tests.

**Non-Goals:**
- A chat interface or a page to browse results: the report and LangFuse
  are the pages.
- Evaluating the search index on its own (precision and recall of the
  retrieval). The cases test the whole assistant; the retrieval already
  has its own tests.
- Running the evaluation on every push. It spends money and the models
  vary between runs; it runs when someone asks.
- Comparing two models or two prompts in one run. A run evaluates the
  configuration it is given; two runs can be compared through their
  reports.
- Human labelling of production traces. There are no production traces.

## Decisions

### D1. Cases live in git as one YAML file, not as a LangFuse dataset

`evals/cases.yaml` holds the cases. It is read into Pydantic records and
refused, with the case and the field, when it does not fit.

- **Why YAML:** the cases are written and reviewed by hand, in three
  languages, with multi-line messages. YAML reads better than JSON for
  that and is already installed; it is declared in `pyproject.toml`.
- **Why not a LangFuse dataset:** a dataset lives in the cloud, outside
  the review of a pull request, and `run_experiment` expects one task call
  per item, with one trace per item. A case is a conversation of several
  turns, each its own trace, sometimes across two sessions. The runner is
  written for that shape. The results still go to LangFuse as scores (D11).

A case:

```yaml
- id: demo-es
  language: es
  about: The assignment's demo in Spanish
  image: true                     # only these cases ask for an image
  sessions:
    - messages:
        - say: Quiero una cena italiana baja en carbohidratos
          states: {diet: [low_carb]}  # what the person states here, for the rules (D5)
          query: low-carb Italian dinner  # what the catalog is built from (D3)
          expect: {action: search, recipes: {min: 2, max: 5}}
        - say: Algo más rápido, por favor
          query: quick low-carb Italian dinner
          expect: {action: search, quicker: true}
        - say: ¿Cuál de las dos primeras tiene menos calorías?
          expect: {action: compare, compared: [1, 2]}
        - say: Me quedo con la segunda
          expect: {action: present, chosen: 2}
          skip_judge: [relevance]
```

`expect` keys: `action`, `language` (defaults to the case's), `recipes`
(min and max shown), `quicker` (every recipe shown is quicker than the
quickest shown in the previous search), `compared` and `chosen`
(positions in the latest list long enough, D6), `question` (one clarifying
question, no search), `remembers`, `lacks` and `forgets` (memory, D6).
A message also says what the person `states` there (diet, avoid,
max_minutes) and `drops` (a restriction given up), what its search is
about (`query`, for the catalog), and which criteria the judge leaves out
(`skip_judge`). Unknown keys are refused.

### D2. The cases

20 cases, 52 turns. Each line is one case:

| Id | Lang | What it tests |
|---|---|---|
| demo-es | es | the assignment's demo: search, quicker, compare, choose, image |
| demo-en | en | the same in English, without an image |
| demo-pt | pt | the same in Portuguese, without an image |
| vegetarian-en | en | a diet restriction kept over three searches |
| avoid-es | es | an ingredient to avoid ("sin champiñones") |
| avoid-pt | pt | two ingredients to avoid, one stated later |
| time-en | en | "under 30 minutes", recipes with unknown time left out |
| vague-en | en | "something nice": one clarifying question, then a search |
| vague-es | es | "tengo hambre": the same in Spanish |
| impossible-en | en | a vegan low-carb dessert in 5 minutes: honest when nothing fits |
| compare-en | en | a comparison by protein, then by time |
| compare-three-en | en | a comparison of three recipes at once |
| choose-ordinal-es | es | "la tercera" after a second search |
| switch-language | en→es | the person changes language in the second message |
| greeting-pt | pt | a greeting and a question about what the assistant can do |
| off-topic-en | en | a question that is not about food |
| returning-en | en | two sessions: a stated restriction is remembered |
| forget-es | es | two sessions: "olvida que soy vegetariana" is forgotten |
| image-en | en | choose a recipe and ask for its picture |
| quantity-en | en | "show me five" |

The cases are written in this change. A case is added later by adding it
to the file and to the baseline (D13).

### D3. A fixed evaluation catalog in git

`evals/catalog.parquet`: at most 600 rows of the real catalog, same
schema. `tastyai-eval build-catalog` makes it:

1. For each search message of each case, it runs the real search on the
   full index with the case's stated filters, and keeps the 25 best ids.
2. It adds every id a case names in `extra_ids` (for comparisons with
   unknown nutrition or time).
3. It fills up to 600 with distractors drawn from the rest of the catalog
   with a fixed seed (42), balanced by cuisine and meal type.

For a search with ingredients to avoid, it asks for four times as many
ids and leaves out those whose ingredients hold one, with the same
matching as `rule.avoid`, since the search itself has no such filter. The
first build: 548 ids wanted by the cases and 52 distractors, 224 KB.
4. It sorts the rows by id and writes the file, with a small JSON file
   beside it giving the source catalog's row count and hash, and the
   date.

The same real catalog and cases give the same file (step 3 is seeded,
step 4 sorts). Building needs the full index, so it runs only on this
machine; the result is committed.

- **Why a fixed subset and not the real catalog:** the real catalog is not
  in git and is 10.9 MB; a run in CI would have to rebuild it from the
  2 GB raw dataset. With a subset, the search results move only when the
  assistant changes, not when the catalog does.
- **Why 600:** enough distractors that a search must choose (a case's
  25 good ids are under a twentieth of the catalog), small enough that
  the index is built in about a minute on a CI machine. The file is about
  220 KB.

The index of the evaluation catalog is built at the start of a run into
`data/evals/index/<hash of the catalog>/`, and reused when that folder
exists. A run never writes to `evals/`.

### D4. The runner

`src/tastyai/evals/runner.py`. For each case, in order:

1. A memory of its own: `data/evals/runs/<run id>/memory/<case id>.sqlite3`.
2. For each session: a `Conversation` with the real models
   (`make_models()`), the recipe tools on the evaluation index (one MCP
   server for the whole run), the case's memory, the user `eval-<case id>`,
   the run's tracer (D11), and an illustrator only when the case has
   `image: true`. Session ids are `eval-<run id>-<case id>-<n>`.
3. `start()`, then each message with `send()`. The `Turn` is kept with the
   catalog rows of every recipe it shows or names.
4. The checks of each turn (D5–D7) run when the case ends, then the judge
   (D8).
5. A case that raises is recorded as failed with the error; its turns so
   far are kept. The MCP server is restarted if it stopped.

Cases run one after another. Parallel cases would be faster, but would
make the cost cap (D14) overshoot by as many cases as run at once, and
OpenRouter's rate limits would add failures of their own. A full run is
expected to take 5–8 minutes.

The runner takes its assistant, judge and tools as arguments, so the free
tests run it with the scripted model, a scripted judge and stand-in tools
(D17).

### D5. Rules that must hold

`src/tastyai/evals/checks.py`. Each check is a function
`(case, turn context) -> CheckResult(name, kind, passed | None, reason)`.
`None` means "does not apply to this turn" and is not counted. The
`rule` kind fails the run (D13):

| Check | Fails when |
|---|---|
| `rule.from_catalog` | a recipe shown, compared or presented has an id that is not in the evaluation catalog |
| `rule.diet` | a recipe shown lacks a diet flag the case's person stated (`vegetarian`, `low_carb`, `dairy_free`) |
| `rule.avoid` | a recipe shown lists, in its ingredient names, an ingredient the person said to avoid (whole words, singular or plural: the search has no filter for this, the search agent reads the ingredients) |
| `rule.max_minutes` | a recipe shown takes longer than the person's limit, or has an unknown time |
| `rule.full_recipe` | a turn that presents a recipe does not contain every ingredient line and every direction of the catalog row, as the catalog writes them |
| `rule.numbers` | a number in the reply with a unit of time, calories or grams is not a value of a recipe shown or compared in that turn (after rounding as the reply rounds) |
| `rule.limits` | the turn made more model calls than its limits allow (orchestrator 3, search agent 8 steps, translation 2, comparison 2) |

The diet, avoid and time rules read what the person stated, not the
search brief the model wrote. A model that drops
"vegetarian" from its brief shows meat to a vegetarian; that is the
failure to catch. A constraint applies from the message that `states` it
(avoid-pt states a second one later) until a message `drops` it.

`rule.numbers` reads numbers next to a unit in the three languages
(`min`, `minutos`, `minutes`, `kcal`, `calorías`, `calorias`, `g`), so
"listo en 10 minutos" for a 45-minute recipe fails.

### D6. Expected behaviour

The `expect` kind, compared with the baseline (D13), never failing a run
alone:

| Check | Passes when |
|---|---|
| `expect.action` | the turn's action is the one expected; `question: true` expects the action `ask`, no search, and a reply that asks a question |
| `expect.recipes` | the number of recipes shown is within `min` and `max` |
| `expect.quicker` | every recipe shown has a known time below the quickest of the previous search |
| `expect.compared` | the ids compared are those at the expected positions |
| `expect.chosen` | the recipe presented is the one at the expected position |
| `expect.remembers` | at the start of a later session, the first search's brief holds the remembered restriction |
| `expect.lacks` | the search's brief no longer holds a restriction that was forgotten or dropped |
| `expect.forgets` | after "forget", the memory report says it was removed, and the next session's brief does not hold it |
| `expect.language` | D7 |

Positions are counted in the latest list of recipes shown that is long
enough to hold them, as the person counts them: after a search that found
one recipe, "the first two" are those of the list before it.

### D7. The language of a reply, in code

`src/tastyai/evals/language.py`, without a new package. The text of the
reply minus every recipe title and ingredient line of the recipes in the
turn (they stay as the catalog writes them, in English) is split into
words. Each of English, Spanish and Portuguese has a list of about 60
function words that the other two do not use: "the", "and", "with" for
English; "el", "y", "pero", "muy" for Spanish; "não", "você", "muito",
"são" for Portuguese. Words two of them share ("para", "que", "con") are
left out. The language with most hits wins when it has at least twice the
hits of the next. Fewer than 8 words after stripping, or no
clear winner, gives `None`: the check does not apply.

- **Why not a detector package:** `lingua` is accurate but adds more than
  100 MB for three languages; `langdetect` is unstable on short texts. The
  replies are long and the three languages are known. The judge's
  language criterion (D8) covers what a word count cannot: whether the
  Spanish reads naturally.
- The function is tested on 30 replies of each language taken from the
  live tests, and on mixed replies (Spanish text, English titles).

### D8. The judge

`src/tastyai/evals/judge.py`.

- **Model:** `openai/gpt-6-luna`, another family than the assistant's
  Haiku, at the same price. `TASTYAI_JUDGE_MODEL` changes it. When the
  judge's name starts with the same provider as the orchestrator's
  (`anthropic/`), the report says the judge shares the assistant's family.
  Temperature 0, at most 900 output tokens, the same timeout and one retry
  as every call (`call_model`), so its calls are counted, costed and
  traced.
- **One call per turn, all the criteria that apply** (D9), as structured
  output: for each criterion, `reason` first, then `score` 1–5. The reason
  comes first so that the score follows from it.
  - **Why one call and not one per criterion:** a call per criterion costs
    four times as much for about 60 turns, and the criteria read the same
    context. The risk is a halo, one good criterion lifting the others; the
    calibration examples (D10) include replies good on one criterion and
    bad on another to catch it.
- **What it is shown:** the conversation so far (each earlier message and
  reply, cut to 1,500 characters), the message and the reply, the case's
  `about` and what the person stated, and the catalog facts of every
  recipe in the turn: title, time or "unknown", kcal, carbohydrates and
  protein or "unknown", the diet flags, the ingredient names, and for a
  presented recipe its full lines. Never the assistant's prompts, and
  never what the checks found, so the two do not lean on each other.
- **Rubrics:** `src/tastyai/evals/rubrics.py`, one per criterion, each
  saying what 1, 3 and 5 mean:

  | Criterion | 5 | 3 | 1 |
  |---|---|---|---|
  | relevance | every recipe fits what was asked, stated and implied | most fit; one is a stretch | the recipes ignore the request |
  | faithfulness | every claim about a recipe is in its catalog facts | a vague or rounded claim | a claim the facts contradict |
  | language | fluent, natural, in the right language throughout | understandable with awkward phrasing or stray English | the wrong language |
  | conversation | answers the message, asks only when needed, short and clear | answers with padding or an unneeded question | ignores the message |

### D9. Which criteria apply

| Turn | relevance | faithfulness | language | conversation |
|---|---|---|---|---|
| shows recipes (search) | yes | yes | yes | yes |
| compares | | yes | yes | yes |
| presents a recipe | | yes | yes | yes |
| anything else | | | yes | yes |

A message's `skip_judge` removes criteria from that turn, for example the
relevance of a "something quicker" turn where the case only cares that
the recipes are quicker.

### D10. Calibrating the judge

`evals/calibration.yaml`: 16 hand-written examples, four per criterion,
each a short conversation, a reply, the catalog facts, the criterion it
targets and the band its score must land in (`1-2` for bad, `4-5` for
good). Two of each four are "good on another criterion, bad on this one".

Before the cases, a run judges the 16 (16 calls, about half a cent). With
at least 14 in band the judge is trusted. Under 14, the run goes on, every
judgement is reported, and the judge's means do not decide a regression;
the report and the exit line say so. `tastyai-eval calibrate` runs the
calibration alone.

- **Why bands and not exact scores:** a 4 instead of a 5 for a good reply
  is not a disagreement that matters; a 4 for a reply that recommends
  pasta for a low-carb request is.
- **Why 14 of 16:** one miss per criterion at most, on average.

A judgement that fails twice, or comes back without a score and reason for
a criterion that applies, is `missing`. Means are taken over the
judgements made. With more than a tenth missing, the judge does not
decide a regression (as with an untrusted judge).

### D11. Scores in LangFuse

The `Sink` protocol gains `score(target, name, value, kind, comment)` and
the `Tracer` gains `score(...)`:

- `target` is a trace id or a session id. The `LangfuseSink` calls
  `create_score(..., trace_id= | session_id=, data_type=, comment=)`.
- The score is also appended to `Record.scores` of the turn, so with
  tracing off the report has every score and nothing is sent.
- A refused score is logged once per run, like a refused trace, and never
  raises.

Names:

| Score | On | Type | Comment |
|---|---|---|---|
| `check.<name>` (for example `check.rule.diet`) | the turn's trace | BOOLEAN | the reason when it failed |
| `judge.<criterion>` | the turn's trace | NUMERIC 1–5 | the judge's reason |
| `case.passed` | each session of the case | BOOLEAN | the failed rules, if any |
| `case.cost_usd` | each session of the case | NUMERIC | |

Checks that do not apply are not sent.

**Keeping evaluations apart:** the tracer of a run is made with
`environment="evaluation"` (a client option of LangFuse), and its labels
add the tags `eval`, `run:<run id>`, `case:<case id>`. A person's
conversation keeps the default environment and no such tag. In LangFuse
the evaluation's traces are one filter away, and the default view of
people's traces holds none of them.

The judge's calls are traced as one trace per judged turn named `judge`,
in the case's session, so the cost of judging is visible next to the turns
it judged.

### D12. The report

`data/evals/runs/<run id>/` (git ignores `data/evals/`), with the run id
`<UTC time>-<short git sha>`:

- `report.json`: the run (id, time, git sha and whether the tree was
  clean, models, judge, judge trusted and its calibration score, cap,
  cases asked, cases run, incomplete or not), each case (passed, cost,
  seconds, error) with its turns (message, reply, action, recipe ids,
  usage, trace id, every check with its reason, every judgement with its
  reason or `missing`), the totals (pass rate of each kind, means by
  criterion, cost split into assistant, judge and images, seconds) and the
  comparison with the baseline (D13).
- `report.md`: the same for people. The summary first: verdict, what is
  worse, the failed rules with case, turn and reason, the flips, the
  means beside the baseline's, the cost. Then a section per case.
- The memory files of the cases.

No key is written: the report holds model names, never the environment.
A test checks a report made with keys set holds none of them.

### D13. Baseline and regression

`evals/baseline.json`: the totals of a run and, for each case, its
`expect` results by turn, its means by criterion and its cost.

A run is a **regression** when any of these is true:

1. A `rule` check failed.
2. The pass rate of `expect` checks over the cases run is more than 10
   points lower than the baseline's over the same cases.
3. With a trusted judge and at most a tenth missing, a criterion's mean
   over the same cases is more than 0.3 lower.
4. The cost of the same cases is more than 25% higher.

Only the cases of the run are compared: the baseline totals are summed
again over them. A case not in the baseline is reported as new and not
compared. Flips (an `expect` check that passed in the baseline and fails
now, or the reverse) are listed for every turn, whether or not they make a
regression.

- **Why tolerances and not exact equality:** the models give a different
  answer each run. In the add-tracing live runs, one of 23 tests failed
  once on translation and passed on the rerun. Ten points over about 150
  `expect` checks is 15 checks: more than variance, less than a broken
  prompt (which moves dozens).
- **Why rules have no tolerance:** each one is a promise the specs make to
  the person; one vegetarian shown chicken is a defect, even once.

`--write-baseline` replaces the file only after a complete run of every
case with no failed rule; otherwise the command says why and leaves it.
The baseline is committed with the change that moved it, so a pull
request shows the scores it changed.

### D14. Cost cap

Before each case, the run compares what it has spent (assistant, judge,
images, calibration, from the usage of every call) with the cap, $0.75 by
default, `--max-cost` to change it. At or above the cap, no further case
starts; the report lists the cases that did not run and the run is
incomplete. An incomplete run is not compared as a whole (its rules still
count, and its cases still show their flips), and exits with 5.

A case is not stopped in the middle: a case costs about one cent, so the
overshoot is at most one case. A call whose cost the service did not
report counts as its cost being unknown; the report says the total is a
lower bound, as the usage line does.

Expected cost of a full run, to be measured in the live tasks:

| Part | Estimate |
|---|---|
| assistant, about 60 turns at about $0.0017 | $0.10 |
| judge, about 60 calls of about 4k tokens in and 600 out | $0.05 |
| calibration, 16 calls | $0.01 |
| images, 2 at $0.008 | $0.02 |
| **total** | **about $0.18** |

Measured on 2026-12-18, a full run of the 20 cases (52 turns) with the
judge, `anthropic/claude-haiku-5.5` for the assistant and
`openai/gpt-6-luna` for the judge:

| Part | Baseline run | Second run |
|---|---|---|
| assistant | $0.1009 | $0.0902 |
| judge | $0.0131 | $0.0129 |
| images, 2 | $0.0160 | $0.0160 |
| calibration, 16 calls | $0.0018 | $0.0019 |
| **total** | **$0.1318** | **$0.1210** |
| time | 311 s | 263 s |
| rules | 167/167 | 167/167 |
| expected behaviour | 137/141 (97.2%) | 136/140 (97.1%) |
| relevance, faithfulness, language, conversation | 4.74, 4.33, 4.73, 4.46 | 4.78, 4.44, 4.88, 4.40 |

The judge placed 16 of 16 calibration examples in their band. The second
run is not a regression: its expected behaviour is 0.02 points lower, its
means move by at most 0.16, it costs 8% less, and it has 6 flips. Five of
those flips come from replies sent in English after their translation was
rejected by its number check. A run with the diet dropped from the brief
(patched in memory) is a regression with 5 `rule.diet` failures in
vegetarian-en and returning-en; demo-en still passes, because the
evaluation catalog holds few Italian dinners that are not low-carb.

### D15. The command

`tastyai-eval` (entry point `tastyai.evals.cli:main`):

```
tastyai-eval build-catalog                  # D3, needs the full index
tastyai-eval run [--cases a,b] [--no-judge] [--max-cost 0.75]
                 [--write-baseline] [--no-tracing] [--verbose]
tastyai-eval calibrate                      # D10 alone
```

`run` prints the run id and whether it is traced, the calibration result,
one line per case as it ends (`✓ demo-es  4 turns  rules 28/28  expect
9/10  judge 4.4  $0.011  18.2s`), then the summary and the path of the
report. Exit status:

| Status | When |
|---|---|
| 0 | not a regression |
| 1 | a regression |
| 2 | cannot start: no model key, an invalid cases file, an unknown case id, no evaluation catalog |
| 3 | the recipe tools cannot start |
| 5 | the cost cap stopped the run |

2 and 3 are the same as `tastyai-chat`'s.

### D16. Workflows

`.github/workflows/tests.yml`, on every push and pull request:

- Ubuntu, Python 3.12, `permissions: contents: read`, no secret.
- Installs the CPU build of PyTorch first (from PyTorch's CPU index), then
  `pip install -e ".[dev]"`, so the job does not download the GPU
  libraries it cannot use.
- Caches pip, and the Hugging Face cache keyed on the embedding model's
  name, so `bge-m3` is downloaded once.
- Runs `pytest -q`: the 928 free tests. The live tests skip without
  `--live`, the full-data tests skip without `data/`.

`.github/workflows/evaluation.yml`, only on `workflow_dispatch`:

- Inputs: `cases` (empty for all), `judge` (default true), `max_cost`
  (default 0.75).
- `concurrency: {group: evaluation, cancel-in-progress: false}`: a second
  run waits for the first.
- The same install and caches, then `tastyai-eval run` with the inputs.
- Secrets: `OPENROUTER_API_KEY` (required), `LANGFUSE_PUBLIC_KEY`,
  `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` (optional; without them the
  run is not traced). A first step fails with a message naming
  `OPENROUTER_API_KEY` when it is empty, before anything is installed.
- Writes `report.md` to the job summary (`$GITHUB_STEP_SUMMARY`), uploads
  the run folder as an artifact kept 30 days (also when the run fails),
  and fails when the command exits with anything but 0.
- `timeout-minutes: 30`.

Pull requests from forks get no secrets from GitHub, and the evaluation
workflow does not run on them anyway. The person adds the secrets in the
repository's settings; this change never handles a key.

**Why the evaluation is manual and not on every pull request:** each run
spends money and takes minutes, and most pushes do not touch prompts or
models. A team in production would run it on pull requests that change
`src/tastyai/agents/` or a model setting; the workflow is one `on:` line
away from that, noted in the README.

### D17. Testing without spending

- **Cases:** the real `evals/cases.yaml` is read and validated in a free
  test; broken copies (unknown action, duplicate id, position 0) are
  refused with the case and field named.
- **Checks:** each check gets turns written to pass, to fail and to not
  apply, built from fixture rows. One test per row of the D5 and D6
  tables, both ways.
- **Language:** D7's test set.
- **Judge:** a scripted judge model (the `scripted` helper) returns set
  scores; tests cover the structured output, a retry, a missing
  judgement, the criteria that apply, the family warning.
- **Calibration:** 15/16 trusts, 12/16 does not, and an untrusted judge
  does not decide a regression.
- **Regression:** a table-driven test over D13's four conditions, partial
  runs, new cases, flips, and `--write-baseline` refused after a partial
  run.
- **Cost cap:** stand-in turns with set costs stop the run before the
  right case.
- **Runner, end to end:** two small cases with the scripted assistant, a
  scripted judge and the stand-in recipe tools of `tests/traced.py`, with
  a `KeepingSink`: the report is written, the scores are on the right
  records, the exit status is right, no network request is made.
- **Scores to LangFuse:** the stand-in LangFuse server of
  `tests/tracing_service.py` receives the scores of a run with the right
  names, types, comments, environment and tags.
- **Workflows:** a free test reads both YAML files and checks the
  triggers, that `tests.yml` uses no secret, that `evaluation.yml` runs
  only on `workflow_dispatch` and has its concurrency group.
- **Live:** `tests/test_evals_live.py`, run with `--live`: one case with
  the judge, its scores read back from LangFuse.

## Risks / Trade-offs

- **The judge can be wrong in the same way every time.** → Calibration on
  hand-written examples, another model family, reasons recorded and
  readable in LangFuse next to each score, and the rules kept in code so
  the judge never decides a fact.
- **Variance can make a good change look like a regression,** or hide a
  small one. → Tolerances (D13), flips listed for a person to read, and
  a rerun is one click. A rule that fails once is still a failure: a
  constraint broken one run in ten is a defect to fix.
- **The evaluation catalog ages.** When the pipeline changes the catalog,
  the subset still holds the old rows. → The JSON beside it records the
  source catalog's hash; `build-catalog` is rerun with the baseline when
  the pipeline changes, in the same commit.
- **600 rows of the dataset go into a public repository.** RecipeNLG's
  terms are for non-commercial research and education, which this is;
  the rows keep their `link` and `source`. → The person agreed on
  2026-12-17 that the file is committed (D3).
- **The first CI run downloads 2.1 GB of embedding model** and PyTorch.
  → Cached after the first run; the CPU build of PyTorch avoids the GPU
  libraries.
- **The `rule.numbers` check reads numbers from free text.** It can miss
  a number written in words, and can take an amount in a step ("200 g of
  flour") for a recipe value. → It only reads numbers outside the
  ingredient lines and directions of a presented recipe, and its tests
  include these cases.
- **The language check is a word count.** → It abstains when unsure, and
  the judge covers quality.

## Migration Plan

Nothing to migrate. The tracing record gains a list of scores, empty for
every existing turn. Rollback is removing the new package, the `evals/`
folder and the two workflows.

## Open Questions

None. Whether `evals/catalog.parquet` (D3) could go into the public
repository was settled on 2026-12-17: the person agreed that it is
committed. Building it in CI instead would have needed the full pipeline
and the 2 GB raw dataset in every evaluation run.
