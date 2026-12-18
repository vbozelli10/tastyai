# Proposal

## Why

After `fix-evaluation-findings`, the full evaluation run found one new miss: in
the case `forget-es`, after the person asked to be forgotten, "¿Qué puedo cenar
hoy?" got a clarifying question instead of a search. It did so in 6 runs of 6.

The cause is not one line of the last change. With the understand prompt as it
was before that change, the same turn also asks, in 4 runs of 4; without the new
"something with beef?" examples it searches, in 4 runs of 4. The rule itself is
on a knife edge. The prompt says to ask when "the request is too vague to
search (for example "I'm hungry")", and says nothing about a message that names
only a meal. Edits elsewhere in the prompt flip the answer.

A person who asks what to have for dinner has said enough to be shown dinners.
A question back is a wasted turn, and it is the first thing the demo's memory
scene would show after "forget me".

## What Changes

- **A named meal, dish or ingredient is enough to search.** The spec says so,
  and the understand prompt's rule for `ask` says it is for a message that
  names none of them ("I'm hungry", "something nice"), with two examples of a
  message that names a meal. The examples are not the evaluation's sentence.
- **Nothing else changes.** A message that names nothing still gets one
  question, and a known preference still means a search, as before.
- **The baseline is written again** after a full run, because the prompt is
  read by every understand call.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `conversation-orchestrator`: a new requirement, "A named meal is enough to
  search", states when a message is enough to search, with three scenarios.
  "Decides what each message needs" is unchanged.

## Impact

- **Code:** `src/tastyai/agents/prompts.py`, the `ask` line of the understand
  prompt. No other code.
- **Tests:** a test of the prompt's text; a live test that "what can I make for
  dinner?" is a search and "I'm hungry" still asks.
- **Evaluation:** `evals/baseline.json` written again after a full run.
- **Docs:** the README's evaluation section, which names this miss.
- **Cost:** 60 more input tokens on every understand call (measured: 4,262
  for "hello", against 4,202 before). No new model call.
