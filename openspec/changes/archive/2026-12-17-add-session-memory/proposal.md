# Proposal

## Why

Every session starts from zero. A person who said "I'm vegetarian and I don't
eat mushrooms" yesterday has to say it again today, and the assistant does
not know which recipe they chose last time. The assignment asks for more:
"implement an efficient way of saving previous session information that
captures relevant information from the user". It also asks to defend "why
the conversational context lives where it does, and how it is preserved".

Today the conversation state lives in the orchestrator, in the memory of the
process, for one session. When the command ends, it is gone.

Three things shape this change:

- **Most of a session is not worth keeping.** "Italian", "in 30 minutes" and
  "something quicker" are about tonight's dinner. "Vegetarian" and "no
  mushrooms" are about the person. Keeping the whole conversation would
  store a lot and tell the next session little.
- **What is worth keeping is already typed.** The orchestrator holds the
  diet restrictions, the ingredients to avoid, the language and the recipe
  chosen as named values in its state. No model is needed to extract them,
  so saving costs nothing and cannot invent a fact.
- **A memory the person cannot see or erase is a problem.** A restriction
  remembered by mistake would silently filter every later search. So the
  assistant says what it remembers when a session starts, and deletes it
  when asked.

## What Changes

- Remember a person between sessions. For each person the assistant keeps:
  - the diet restrictions (low-carb, vegetarian, dairy-free),
  - the ingredients to avoid,
  - the language of the conversation,
  - the recipes chosen (id, title and date; the last 10),
  - a short record of each session that searched or chose (date, what was
    looked for; the last 5).
- Keep nothing else: no message, no limit of time, carbohydrates or
  calories, no recipe that was only suggested.
- Save by code, from the conversation state, after each turn in which one of
  those values changed. No model call writes the memory.
- Start a session from what is remembered:
  - the remembered restrictions and ingredients to avoid apply to the first
    search,
  - the conversation starts in the remembered language,
  - the model is told which recipes the person chose before.
- Welcome a returning person with what is remembered, written by code and in
  their language, so that a wrong memory is seen at once.
- Keep memory equal to what the person last said: a restriction they drop
  ("I eat meat again") is dropped from memory after that turn.
- Answer two new kinds of message, both by code:
  - "what do you remember about me?" lists what is stored,
  - "forget what you know about me" deletes it.
- Let the person ask again for a recipe they chose in an earlier session
  ("show me the recipe I chose last time"). Its image is the stored one, so
  it costs nothing.
- Tell people apart by a name given to the terminal command (`--user`).
  Without it, everyone on the machine is the same person, `default`.
- Never let memory break a conversation: when the memory file cannot be read
  or written, the session runs as for a new person and the turn reports it.
- Report, for each turn, whether memory was saved, unchanged, switched off
  or failed. Tracing will use this later.
- Add to the terminal command: `--user NAME`, `--no-memory` (read nothing,
  save nothing) and `--forget` (delete that person's memory and stop).

Out of scope for this change:

- Continuing an earlier session where it stopped: its messages, its
  suggestions and its comparison. A new session starts a new conversation
  that knows the person.
- Tastes the person did not state as a restriction ("I like spicy food",
  "my kids hate fish"), and learning from what they choose. Only the typed
  values of the state are kept.
- Leaving out of new suggestions the recipes chosen before. They can be
  suggested again.
- Accounts, passwords, or any proof of who the person is.
- Memory shared between machines.
- Tracing and the evaluation suite.

## Capabilities

### New Capabilities
- `session-memory`: what the assistant keeps about a person between
  sessions. What is stored and what is not, how people are told apart, the
  limits on what is kept, forgetting, and what happens when the memory
  cannot be read or written.

### Modified Capabilities
- `conversation-orchestrator`: gains requirements for starting a session
  from what is remembered, welcoming a returning person, saving after each
  turn, showing and forgetting the memory on request, presenting again a
  recipe chosen earlier, reporting the memory of each turn, what memory may
  cost, and what the terminal command does with the person's name. Four
  existing requirements change:
  - "Owns the conversation state": a session of a returning person starts
    with what is remembered.
  - "Decides what each message needs": a fifth action, for messages about
    the memory itself.
  - "Presents the chosen recipe in full": a recipe chosen in an earlier
    session can be chosen again.
  - "Detects the language of each message": until a message shows a
    language, the conversation is in the remembered language.

`recipe-agent`, `recipes-mcp`, `recipe-search`, `recipe-catalog` and
`recipe-image` do not change. The search agent never sees the memory: it
gets a brief, as before, and the brief already holds the restrictions.

## Impact

- New code: one module that reads and writes the memory file.
- Changed code: the orchestrator (memory read when a session starts, one new
  step at the end of the turn, one new action), its records and prompt, the
  replies written by code, the settings and the terminal command.
- No new dependency: the memory is one SQLite file, written with the
  `sqlite3` module of Python.
- New folder: `data/memory/`, ignored by git.
- Cost:
  - Saving and reading make no model call.
  - Every call of the understand step gets longer by the action for memory
    messages and, for a returning person, by the recipes chosen before. The
    estimate was under 200 input tokens. The live run measured 306 for the
    action, for everyone, and 114 more for a returning person: about
    $0.00004 a call together.
  - The welcome of a returning person who does not write in English is
    translated: up to 2 model calls when the session starts, about $0.0003.
    Measured: 1 call and 1.1 seconds for a welcome in Spanish.
    In English it costs nothing.
  - A recipe chosen again in a later session reuses its image: no request.
- What is stored on the machine: the restrictions, the ingredients to avoid,
  a language code, recipe ids and titles, dates, and a few words about what
  each session looked for. No message of the person is stored.
- Tests: tests on a memory file in a temporary folder, and conversations
  with the scripted model that span two sessions; they cost nothing. One
  live test with two sessions of the same person.
- Later changes:
  - Tracing can show the read at the start and the save at the end of each
    turn as steps.
  - The evaluation suite can check that a restriction stated in one session
    holds in the next.
  - A chat interface would pass its own id for the person in place of
    `--user`.
