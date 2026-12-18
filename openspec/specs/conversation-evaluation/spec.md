# conversation-evaluation Specification

## Purpose

Defines how the assistant is evaluated: the cases and the catalog they run
on, the checks written in code and the judgements of a second model, how a
run is recorded and reported, what counts as a regression against the saved
baseline, what a run may cost, and how the evaluation runs on this machine
and in continuous integration.

## Requirements

### Requirement: Holds a fixed set of evaluation cases
The system SHALL keep its evaluation cases in one file in the repository.
A case SHALL have an id, the language it is written in, one or more
sessions of messages, and for each message what is expected of the reply.
The cases SHALL cover English, Spanish and Portuguese, and the
conversation of the assignment's demo. A file that is not valid SHALL be
refused, with the case and the field named, before any model is called.

#### Scenario: The demo conversation is a case
- **WHEN** the cases are read
- **THEN** one case is the conversation of the assignment in Spanish: a low-carb Italian dinner, something quicker, a comparison and a choice

#### Scenario: Three languages
- **WHEN** the cases are read
- **THEN** there are cases written in English, in Spanish and in Portuguese

#### Scenario: A case with a mistake
- **WHEN** a case expects an action that does not exist
- **THEN** the evaluation stops before any model call
- **AND** the message names the case and the field

#### Scenario: Two cases with one id
- **WHEN** two cases have the same id
- **THEN** the file is refused, and the message names the id

### Requirement: Runs on a fixed evaluation catalog
Every evaluation SHALL search the same recipes: an evaluation catalog kept
in the repository, of at most 600 recipes taken from the real catalog. It
SHALL be built by a command from the real catalog and the cases, and the
same inputs SHALL build the same catalog. An evaluation SHALL refuse to
start when the evaluation catalog is missing.

#### Scenario: The same recipes in every run
- **WHEN** the evaluation runs on this machine and in continuous integration
- **THEN** both search the same evaluation catalog

#### Scenario: Building the catalog twice
- **WHEN** the evaluation catalog is built twice from the same real catalog and the same cases
- **THEN** the two files hold the same recipes in the same order

#### Scenario: The catalog is missing
- **WHEN** the evaluation is started and the evaluation catalog is missing
- **THEN** it stops before any model call with a message that says how to build it

### Requirement: Holds each case with the real assistant
For each case the evaluation SHALL hold the conversation with the real
models and the real recipe tools on the evaluation catalog, with a memory
of its own that starts empty. Images SHALL be made only in the cases that
ask for one. Cases SHALL run one after another. A case that cannot finish
SHALL be recorded as failed, with the reason, and the next case SHALL run.

#### Scenario: A case of two sessions
- **WHEN** a case has two sessions of one person
- **THEN** the second session starts with what the first one left in the memory of the case

#### Scenario: Cases do not share a memory
- **WHEN** a case states a restriction and the next case does not
- **THEN** the next case starts with nothing remembered

#### Scenario: No image unless asked
- **WHEN** a case chooses a recipe and does not ask for an image
- **THEN** no image is requested

#### Scenario: A case that breaks
- **WHEN** a case cannot finish because the recipe tools stop answering
- **THEN** that case is recorded as failed with the reason
- **AND** the evaluation goes on with the next case

### Requirement: Checks the rules that must always hold
The evaluation SHALL check in code, for every reply, the rules the
assistant guarantees: recipes come from the tools, diet restrictions and
ingredients to avoid are kept, a time limit is kept, the full recipe and
the numbers shown are the catalog's, and a turn stays within its limits of
model calls. The failure of one of these rules SHALL fail the evaluation,
whatever the baseline.

#### Scenario: A recipe that is not in the catalog
- **WHEN** a reply suggests a recipe whose id is not in the evaluation catalog
- **THEN** the check of the source of the recipes fails for that turn
- **AND** the evaluation fails

#### Scenario: A vegetarian request
- **WHEN** the person asked for vegetarian recipes and a recipe shown is not vegetarian
- **THEN** the check of the restrictions fails for that turn

#### Scenario: An ingredient to avoid
- **WHEN** the person asked to avoid mushrooms and a recipe shown lists mushrooms
- **THEN** the check of the ingredients to avoid fails for that turn

#### Scenario: A time limit
- **WHEN** the person asked for 30 minutes or less and a recipe shown takes longer or has no known time
- **THEN** the check of the time limit fails for that turn

#### Scenario: The full recipe
- **WHEN** the person chose a recipe and the ingredients or directions shown differ from the catalog's
- **THEN** the check of the full recipe fails for that turn

#### Scenario: A number in a reply
- **WHEN** a reply gives a time, calories or carbohydrates for a recipe that differ from the catalog's
- **THEN** the check of the numbers fails for that turn

#### Scenario: All rules kept
- **WHEN** every reply of every case keeps every rule
- **THEN** no rule fails, and the evaluation is decided by the rest of the comparison

### Requirement: Checks the expected behaviour of the model
The evaluation SHALL check in code what each message expects of the
model: the action taken (search, present, compare, answer, ask a question,
memory), the language of the conversation, how many recipes were shown,
the recipe presented, the recipes compared, and what the memory kept or
forgot. These checks SHALL be compared with the baseline instead of
failing the evaluation one by one.

#### Scenario: A vague request
- **WHEN** a message expects a clarifying question and the reply asks one question without a search
- **THEN** the check of the action passes

#### Scenario: A search where a comparison was expected
- **WHEN** a message expects a comparison and the assistant searched instead
- **THEN** the check of the action fails for that turn
- **AND** the evaluation does not fail for this check alone

#### Scenario: The recipe chosen
- **WHEN** a message says "the second one" and the recipe presented is the second recipe shown
- **THEN** the check of the recipe presented passes

#### Scenario: A remembered restriction
- **WHEN** the second session of a case starts and the first stated "I'm vegetarian"
- **THEN** the check of the memory passes when the first search of the second session is vegetarian

### Requirement: Checks the language of each reply in code
The evaluation SHALL check in code that each reply is written in the
language the message expects, among English, Spanish and Portuguese,
leaving out the recipe titles and ingredient lines copied from the
catalog, which stay as the catalog has them.

#### Scenario: A reply in Spanish
- **WHEN** a message in Spanish gets a reply in Spanish with English recipe titles
- **THEN** the check of the language passes

#### Scenario: A reply left in English
- **WHEN** a message in Portuguese gets a reply in English
- **THEN** the check of the language fails for that turn

### Requirement: Judges replies with a second model
The evaluation SHALL ask a model of another family than the assistant's to
score replies from 1 to 5 on four criteria: relevance, faithfulness to the
recipe data, language, and conversation. Each criterion SHALL have a
written rubric that says what 1, 3 and 5 mean. The judge SHALL give its
reason before its score. It SHALL be shown the conversation and the
catalog data of the recipes shown, never the assistant's prompts.

#### Scenario: Relevance of a search
- **WHEN** the person asked for a low-carb Italian dinner and the reply shows three low-carb Italian dinners
- **THEN** the judge scores the relevance of that turn with a reason

#### Scenario: A claim the recipe does not support
- **WHEN** a reply says a recipe is "ready in 10 minutes" and its catalog time is 45 minutes
- **THEN** the judge is shown the catalog time with the reply, so that it can score the faithfulness low

#### Scenario: Another family
- **WHEN** the judge's model is set to a model of the assistant's family
- **THEN** the evaluation says so in its report

### Requirement: Judges each turn only on what applies to it
The evaluation SHALL judge relevance only for turns that show recipes,
faithfulness only for turns that state facts about recipes, language for
every turn, and conversation for every turn. A message of a case SHALL be
able to name criteria to leave out.

#### Scenario: A greeting
- **WHEN** the person says "hello" and the reply shows no recipe
- **THEN** that turn is judged on language and conversation only

#### Scenario: A comparison
- **WHEN** a reply compares two recipes
- **THEN** that turn is judged on faithfulness, language and conversation

### Requirement: Trusts the judge only when it agrees with hand-written examples
The evaluation SHALL keep hand-written calibration examples, good and bad
replies for each criterion with the band their score must fall in. Before
judging the cases, a run SHALL judge them. When fewer than 14 of 16 land in
their band, the run SHALL say the judge is not trusted, report its scores,
and not use them to decide a regression.

#### Scenario: A calibrated judge
- **WHEN** 15 of the 16 calibration examples land in their band
- **THEN** the judge is trusted for this run, and the report says 15 of 16

#### Scenario: A judge that disagrees
- **WHEN** 12 of the 16 calibration examples land in their band
- **THEN** the report says the judge is not trusted
- **AND** the judge's scores do not decide whether the run is a regression

#### Scenario: A bad reply scored high
- **WHEN** a calibration example recommends a pasta bake for a low-carb request and the judge scores its relevance 4
- **THEN** that example is out of its band

### Requirement: A failed judgement is missing, not low
When the judge gives no answer, or an answer that is not a score with a
reason after one retry, the judgement SHALL be recorded as missing. A
missing judgement SHALL not count as a low score, and the report SHALL
say how many judgements are missing.

#### Scenario: The judge cannot be reached
- **WHEN** the judge's model cannot be reached for one turn
- **THEN** that turn's judgements are recorded as missing
- **AND** the means are taken over the judgements that were made

#### Scenario: Too many missing
- **WHEN** more than a tenth of the judgements of a run are missing
- **THEN** the judge's scores do not decide whether the run is a regression, and the report says why

### Requirement: Records the results on the traces
When tracing is on, each check and each judgement SHALL be recorded as a
score on the trace of its turn, a judgement with its reason as comment.
Each case SHALL have on its session whether it passed and what it cost.
The judge's own calls SHALL be traced in the session of the case, apart
from the turns. With tracing off, the evaluation SHALL run and report the
same.

#### Scenario: A failed check in the tracing service
- **WHEN** the check of the restrictions fails for a turn and tracing is on
- **THEN** the trace of that turn holds a score for that check that says it failed

#### Scenario: A judgement in the tracing service
- **WHEN** the judge scores the relevance of a turn 2
- **THEN** the trace of that turn holds the score 2 with the judge's reason

#### Scenario: Without tracing
- **WHEN** the evaluation runs with no keys of the tracing service
- **THEN** it reports the same checks and judgements, and sends nothing

### Requirement: Writes a report of each run
Each run SHALL write a report: a file for programs and a page for people.
It SHALL give, for each case, its turns with the result of each check and
each judgement with its reason, and for the run, the pass rates, the means
by criterion, the cost, the time, the models, the version of the code and
the comparison with the baseline.

#### Scenario: Reading a failure
- **WHEN** a check failed in one turn of one case
- **THEN** the report names the case, the turn, the message, the check and why it failed

#### Scenario: The cost of a run
- **WHEN** a run ends
- **THEN** the report gives its cost split into the assistant's calls, the judge's calls and the images

### Requirement: Decides a regression against a saved baseline
The repository SHALL hold a baseline: the result of an earlier run. A run
SHALL be a regression when a rule that must hold fails, when the pass rate
of the expected behaviour is more than 10 points lower, when a criterion's
mean is more than 0.3 lower with a trusted judge, or when the cost is more
than 25% higher. Only the cases of the run SHALL be compared.

#### Scenario: No change
- **WHEN** a run passes every rule, its pass rate is 2 points lower and its means are 0.1 lower
- **THEN** the run is not a regression

#### Scenario: A worse prompt
- **WHEN** a run's mean relevance is 3.6 and the baseline's is 4.2, with a trusted judge
- **THEN** the run is a regression, and the report names relevance

#### Scenario: A more expensive run
- **WHEN** a run of the same cases costs 30% more than the baseline
- **THEN** the run is a regression, and the report names the cost

#### Scenario: Some cases
- **WHEN** a run holds 3 of the cases
- **THEN** it is compared with the baseline of those 3 cases only

#### Scenario: Flips are named
- **WHEN** an expected check passed in the baseline and fails in the run, and the pass rate stays within 10 points
- **THEN** the report lists the flip, and the run is not a regression for it

### Requirement: Writes a new baseline only when asked
A run SHALL write a new baseline only when asked to, and only when it
holds every case and no rule that must hold failed. Otherwise the baseline
SHALL be left as it is.

#### Scenario: Asked after a good run
- **WHEN** a run of all cases with no rule failed is asked to write the baseline
- **THEN** the baseline is replaced by that run's results

#### Scenario: Asked after a partial run
- **WHEN** a run of 3 cases is asked to write the baseline
- **THEN** the baseline is left as it is, and the command says why

### Requirement: Limits what a run may cost
A run SHALL stop before its next case once what it has spent reaches its
cost cap, $0.75 unless another is given. The report SHALL say the run is
incomplete and which cases did not run, and the run SHALL end with its own
exit status. An incomplete run SHALL not be compared as a whole.

#### Scenario: The cap is reached
- **WHEN** a run has spent $0.76 after its 15th case
- **THEN** no further case starts
- **AND** the report lists the cases that did not run

#### Scenario: A lower cap
- **WHEN** the run is given a cap of $0.10
- **THEN** it stops before the first case that would start after $0.10 was spent

### Requirement: Can run part of the evaluation
The evaluation SHALL be able to run the cases named, and to run the checks
without the judge, which then makes no call to the judge's model.

#### Scenario: Two cases
- **WHEN** the evaluation is asked for the cases "demo-es" and "pt-avoid"
- **THEN** only those two cases run

#### Scenario: Without the judge
- **WHEN** the evaluation is asked to run without the judge
- **THEN** no call is made to the judge's model, and the report has no judgement

#### Scenario: An unknown case
- **WHEN** the evaluation is asked for a case id that does not exist
- **THEN** it stops before any model call and names the id

### Requirement: The evaluation command
A terminal command SHALL build the evaluation catalog, run the
evaluation, and calibrate the judge alone. Running SHALL print one line
for each case as it ends and a summary at the end, and SHALL exit with 0
when the run is not a regression, 1 when it is, 2 when it cannot start, 3
when the recipe tools cannot start, and 5 when the cost cap stopped it.

#### Scenario: A run that passes
- **WHEN** the evaluation runs and is not a regression
- **THEN** the command prints a line per case and a summary, and exits with 0

#### Scenario: A regression
- **WHEN** the evaluation is a regression
- **THEN** the summary names what is worse, and the command exits with 1

#### Scenario: Calibrating alone
- **WHEN** the command is asked to calibrate the judge
- **THEN** it judges the calibration examples only, prints how many landed in their band, and makes no conversation

### Requirement: Needs the keys only for what spends
The evaluation SHALL check before any call that the key of the model
service is set, and stop with a message that names it when it is not. The
keys of the tracing service SHALL be optional. No key SHALL be printed,
written to the report or recorded.

#### Scenario: No model key
- **WHEN** the evaluation is started without the key of the model service
- **THEN** it exits with 2 and names the variable to set, before any call

#### Scenario: No key in the report
- **WHEN** a run ends with every key set
- **THEN** neither the report nor its output holds any key

### Requirement: The free tests run on every change pushed
The repository SHALL have a workflow that runs the tests that spend
nothing on every push and every pull request, and fails when one fails. It
SHALL use no secret, and SHALL not run the live tests or the evaluation.

#### Scenario: A push
- **WHEN** a commit is pushed to any branch
- **THEN** the workflow runs the tests that spend nothing and reports pass or fail on that commit

#### Scenario: A pull request from elsewhere
- **WHEN** a pull request is opened
- **THEN** the workflow runs without access to any secret

### Requirement: The evaluation runs in continuous integration when started by hand
The repository SHALL have a workflow that runs the evaluation only when a
person starts it, optionally for some cases or without the judge. It
SHALL read the keys from the repository's secrets, keep the report as an
artifact, show the summary on the run's page, fail when the run is a
regression, and never run twice at the same time.

#### Scenario: Started by hand
- **WHEN** a person starts the evaluation workflow
- **THEN** it runs the evaluation on the evaluation catalog and keeps the report

#### Scenario: Never on its own
- **WHEN** a commit is pushed
- **THEN** the evaluation workflow does not run

#### Scenario: A regression in continuous integration
- **WHEN** the evaluation in the workflow is a regression
- **THEN** the workflow fails, and its page shows what is worse

#### Scenario: A missing secret
- **WHEN** the workflow is started and the model key is not among the secrets
- **THEN** it fails before any call, with a message that names the secret to add

#### Scenario: Started twice
- **WHEN** a person starts the workflow while it is running
- **THEN** the second run waits until the first has ended

### Requirement: Can be tested without spending
The whole evaluation SHALL be able to run with stand-ins for the models,
the judge and the recipe tools, so that the cases, the checks, the
judgements, the report, the comparison with the baseline and the cost cap
are tested by the free tests.

#### Scenario: A run with stand-ins
- **WHEN** the evaluation runs with a scripted assistant, a scripted judge and stand-in recipe tools
- **THEN** it writes a report and decides a regression as with the real models, without any network request

#### Scenario: Every check fails when it should
- **WHEN** each check is given a turn written to break it
- **THEN** that check fails, and every other check of that turn gives the result written for it

### Requirement: Works with the real models
With the real models, the evaluation of every case SHALL keep every rule
that must hold, and its cost SHALL be recorded as the first baseline.

#### Scenario: The first full run
- **WHEN** the evaluation of every case runs with the real models and the judge
- **THEN** no rule that must hold fails
- **AND** the run's cost, time and scores are written as the baseline
