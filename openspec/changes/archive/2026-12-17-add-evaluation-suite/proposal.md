# Proposal

## Why

The assistant is tested today in two ways, and neither is an evaluation.
The 814 tests replace the model with a scripted one: they prove the code
does what the specs say, whatever the model answers, but not that the real
model answers well. The 23 live tests call the real models, but each one is
a hand-written script with its own asserts, its result is pass or fail in a
terminal, and nothing compares one run with the last.

The assignment asks for "an evaluation suite similar to what we would use to
run on regression in a CI/CD environment in prod", and "in the demo it is
expected that you have evaluation suites with both deterministic code and
LLM-as-a-judge". A change to a prompt, a model or a setting must be able to
answer one question before it is merged: is the assistant worse than before?

Five things shape this change:

- **Most rules are already code, so they can be checked by code.** Recipes
  come only from the tools, diet flags and ingredients to avoid are never
  broken, the full recipe and the numbers of a comparison are the catalog's,
  a turn has a maximum number of calls. A failure of any of these is a bug,
  never a matter of taste.
- **Some qualities only a reader can judge.** Whether the recipes fit "a
  light dinner for a hot day", whether a reply claims something the recipe
  does not say, whether the Spanish reads naturally. A second model, with a
  fixed rubric, is the reader that can run on every change.
- **The real models give a different answer each run.** One run that fails
  a check the last one passed may be noise. A regression has to be judged
  against a saved baseline, with a tolerance, and the hard rules apart.
- **The budget is limited.** A run must have a known cost, stop at a cap,
  and run only when someone asks for it. The free tests run on every push.
- **The tracing service is already there.** Each turn is a trace in
  LangFuse; the result of each check can be a score on that trace, so a
  failure can be opened and read step by step.

## What Changes

- A set of evaluation cases in one file in git: about 20 conversations of
  one or more messages, in English, Spanish and Portuguese, from the
  assignment's demo to vague requests, impossible constraints, comparisons,
  a change of language and a returning person. Each message says what is
  expected of the reply.
- A fixed evaluation catalog in git: a few hundred recipes taken once from
  the real catalog, chosen to hold good answers to the cases and
  distractors. Every run searches the same recipes, here and in CI.
- A runner that holds each case with the real assistant: the real models,
  the real recipe tools on the evaluation catalog, a memory file of its own,
  and no images except in the cases that ask for one.
- Deterministic checks, written in code, of every reply. Two kinds: rules
  that must always hold (a failure fails the run), and expected behaviour of
  the model (the right action, the right language, a clarifying question
  when the request is vague), compared with the baseline.
- LLM-as-a-judge: a model of another family scores replies from 1 to 5 on
  four criteria (relevance, faithfulness to the recipe data, language,
  conversation), each with an anchored rubric, giving its reason. The
  judge is calibrated against hand-written good and bad replies before its
  scores are trusted.
- Scores on the traces: with tracing on, each check and each judgement is a
  score on the trace of its turn, with the reason as its comment, and each
  case has its result and cost on its session.
- A report for each run (JSON and Markdown) and a baseline in git. The run
  fails when a hard rule fails, or when a pass rate, a judge score or the
  cost is worse than the baseline by more than its tolerance. A new
  baseline is written only when asked.
- A cost cap for a run, and options to run some cases, or the checks
  without the judge.
- A terminal command, `tastyai-eval`, to build the evaluation catalog, run
  the evaluation and calibrate the judge.
- Two GitHub Actions workflows: the free tests on every push and pull
  request; the evaluation started by hand, with the keys as repository
  secrets the person sets, its report kept as an artifact.

## Capabilities

### New Capabilities
- `conversation-evaluation`: the cases, the evaluation catalog, the runner,
  the deterministic checks, the judge and its calibration, the report, the
  baseline and what counts as a regression, the cost cap, the command, and
  the two workflows.

### Modified Capabilities
- `conversation-tracing`: scores can be recorded on the trace of a turn and
  on a session, and the traces of an evaluation are kept apart from those
  of normal use.

## Impact

- New package `src/tastyai/evals/`: the cases, the runner, the checks, the
  judge, the report and the command.
- New folder `evals/`: the cases, the judge's calibration examples, the
  evaluation catalog and the baseline. Reports are written to `data/evals/`,
  which git ignores.
- `src/tastyai/agents/tracing.py`: a way to record a score, and the
  environment of a trace.
- `src/tastyai/agents/llm.py` and `settings.py`: the judge's model
  (`TASTYAI_JUDGE_MODEL`, default `openai/gpt-6-luna`) and the limits of an
  evaluation.
- `pyproject.toml`: the `tastyai-eval` command, and `pyyaml`, which the
  project already installs through another package, declared.
- New `.github/workflows/tests.yml` and `.github/workflows/evaluation.yml`.
- `README.md`: an "Evaluation" section, the command, the workflows, the
  secrets to set, the measured cost of a run.
- Cost: about $0.20 a run with the judge, measured in the live tasks; the
  free tests cost nothing. The conversation itself is unchanged.
