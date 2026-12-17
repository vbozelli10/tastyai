# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **The conversation state lives in the orchestrator, for one session.** It
  is the state of a LangGraph graph, kept by a checkpointer in the memory of
  the process. It holds the messages, the preferences, the recipes shown,
  the recipe chosen and the language. When the command ends, it is gone.
- **The preferences are a typed record.** One part is about the person:
  three diet restrictions (low-carb, vegetarian, dairy-free) and a list of
  ingredients to avoid. The other part is about the meal wanted now: a
  description ("Italian dinner") and limits of time, carbohydrates and
  calories.
- **The understand step returns the complete preferences every turn.** The
  model reads "Preferences so far" in the state and returns all of them,
  updated. A preference that is in the state when a session starts is
  therefore handled like one stated a turn ago.
- **A turn is a fixed graph:** understand, then respond, search, present or
  compare, then localize (translate a reply code wrote). `present` also
  starts the image step.
- **Replies that state facts are written by code** in English and
  translated by one model call, which code checks line by line (same lines,
  same numbers, titles kept). A failed translation is tried once more, then
  the English reply is sent.
- **A recipe can be chosen only if it was shown in the session.** The
  understand step names an id; code checks it against the recipes shown.
- **The image of a recipe is stored by recipe id** and reused in any
  session. That is already a memory, of the catalog and not of the person.
- **Measured on a scripted conversation of 3 turns** (a request, "something
  quicker", a choice; short test recipes):

  | | Characters of JSON |
  |---|---:|
  | The conversation state at the end | 4,770 |
  | Of which the messages | 1,265 |
  | All 15 checkpoints the graph kept for the session | 45,060 |
  | The values this change keeps for that session | 312 |

- **The LangGraph SQLite checkpointer is not installed.** It is a separate
  package. Python's own `sqlite3` module is there (SQLite 3.45).
- **The local Qdrant index can be open in one process only,** and the
  recipes MCP server holds it.
- **Nobody signs in.** The terminal command has no notion of who is typing.

## Goals / Non-Goals

**Goals:**
- A person who comes back does not repeat their diet restrictions and the
  ingredients they avoid, is answered in their language, and can ask again
  for a recipe they chose.
- Saving is efficient in the three ways that matter here: no model call, a
  few hundred bytes for a person, and at most one small write per turn.
- The person sees what is remembered when a session starts, and can change
  or delete it in the conversation.
- A broken memory file never stops a conversation.
- The design answers the assignment's question: where the context lives,
  and how it is preserved.

**Non-Goals:**
- Continuing an earlier session where it stopped.
- Remembering tastes that are not typed values of the state.
- Using what the person chose to rank new suggestions.
- Accounts and authentication.
- A memory that several machines share.

## Decisions

### D1. Two kinds of memory, in two places
| | Session state | Memory of the person |
|---|---|---|
| Holds | Messages, preferences, recipes shown, recipe chosen, language | Diet restrictions, ingredients to avoid, language, recipes chosen, a line per session |
| Lives | In the orchestrator's graph, in the process | In one file on disk |
| Lasts | One session | Until the person asks to forget it |
| Read by | Every step of every turn | Once, when a session starts |
| Written by | Every step of every turn | One step at the end of the turn |

- The orchestrator still owns both: it is the only component that reads or
  writes the memory. The search agent gets a brief, as before.
- **Why not keep the whole state between sessions:** most of it is about a
  dinner that is over. Giving yesterday's messages and suggestions to the
  model would cost tokens on every call and would confuse "the first one"
  with a list from another day.
- **Why the memory is not the transcript, summarized later:** see D3.

### D2. What is remembered
| Kept | Why |
|---|---|
| Low-carb, vegetarian, dairy-free | A diet restriction is about the person. It is also the value that does harm when forgotten |
| Ingredients to avoid | The same |
| Conversation language | So that a session starts in it before the first long message |
| Recipes chosen: id, title, date | The person can ask for one again. A final choice is the clearest signal a session gives |
| A line per session: date, what was looked for | "Previous session information" in the words of the assignment, for the welcome |

| Not kept | Why |
|---|---|
| The messages | See D1. Also the most private part of a session |
| The description of what is wanted | "Italian dinner" is tonight's wish. It is kept only as the line of the session, never as a preference |
| Limits of time, carbohydrates and calories | "In 30 minutes" is about tonight. A limit that silently applied a week later would hide good recipes |
| Recipes suggested and not chosen | Many, and they say little |
| Images | Already stored by recipe id |

- **The risk of this rule:** "a low-carb dinner" said once becomes a
  restriction of every later session. The welcome names it at the start of
  the next session (D11), and saying "not low-carb today" removes it (D8).
- **Alternative rejected:** a new field in which the model says whether a
  restriction is lasting or for today. One more judgement by the model,
  wrong in ways nobody sees. A rule the person can see and undo is safer.

### D3. Code saves the memory. No model call
The values of D2 are named values of the conversation state. The save step
copies them.
- **Alternative rejected:** a model call that summarizes the session when
  it ends.
  - It costs a call for every session, also for one that learned nothing.
  - A summary is text. The next session's model would have to read
    "vegetarian" out of a sentence, and code could not apply it to a search.
  - A summary can state a preference the person never gave.
  - The terminal can be closed at any moment: there may be no "end".
- **Alternative rejected:** a memory agent that decides what to store. The
  decision is the same every time (D2), so there is nothing to decide.
- **What is lost:** tastes that are not typed ("I like it spicy"). They are
  out of scope. A later change can add a typed field for them, filled by
  the understand step like the others.

### D4. A person is a name
- The name is given to whatever starts the conversation. The terminal
  command takes it as `--user NAME`. Without it the name is `default`.
- A name holds letters, digits, hyphens and underscores, at most 40
  characters, and is stored in lowercase. Another name is refused.
- **Why no account:** the command runs on the person's own machine. A name
  is enough to keep two people of one household apart.
- **Why `default` and not the name of the system user:** the memory file
  would then hold a real login name nobody chose to give.
- A chat interface would pass its own id in the same place.

### D5. One SQLite file, written with Python's own module
The file is `data/memory/memory.sqlite3`. `data/memory/` is ignored by git.

| Table | One row per | Columns |
|---|---|---|
| `people` | Person | name, low_carb, vegetarian, dairy_free, avoid_ingredients (JSON list), language, updated_at |
| `chosen_recipes` | Person and recipe | name, recipe_id, title, chosen_at, session_id |
| `sessions` | Session | session_id, name, started_at, updated_at, description, language |

- Times are UTC, in ISO 8601 text. The welcome shows the date only.
- The file holds its version number (`PRAGMA user_version`). This change
  writes version 1.
- **Why SQLite:** a save is a transaction (all of it or none), two
  terminals can use the file at once, and it needs no server and no new
  dependency.
- **Alternative rejected:** the LangGraph SQLite checkpointer.
  - It keeps every checkpoint of the graph: the whole state after every
    step, 45,060 characters for the 3 turns measured above. That is the
    transcript, which D1 decided not to keep.
  - It restores a session. It does not tell a new session who the person
    is: a new session has a new id and an empty state.
  - It is a new dependency.
- **Alternative rejected:** a JSON file per person. Two terminals writing
  it would lose one of the writes, and a write cut half way leaves no file.
- **Alternative rejected:** the vector database. The facts are few and
  typed, and they are read by name, exactly. A search by meaning would
  bring back text for the model to interpret. The local index is also open
  in another process.
- **Alternative rejected:** an MCP server for the memory. An MCP server is
  for tools a model chooses to call, or for data several agents share. The
  memory is read and written by one component at fixed moments, and no
  model decides when. See also the recipe image, for the same reason.

### D6. Read once, when the session starts
- Whatever starts a conversation gives it the memory and the name. The
  conversation reads the person's memory before the first message.
- What was read goes into the session state:
  - the three restrictions and the ingredients to avoid become the
    preferences of the session,
  - the language becomes the conversation language,
  - the recipes chosen and the latest session go into a new state field,
    `remembered`.
- Nothing is read again during the session. A second terminal that saves
  for the same person meanwhile is not seen until the next session.
- The values read are given to the graph together with the first message,
  as part of its input. Until then the conversation holds them itself, so
  the state can be looked at before anything is sent.
- **Why the restrictions go into the preferences, and not into a separate
  "profile":** every rule that exists already then applies to them with no
  new code. The brief carries them, the search agent's checks enforce them,
  and the person changes them like any preference.

### D7. Saved at the end of each turn, when something changed
A new last step of the turn, `remember`, runs after `localize`.
- It compares the values of D2 in the state with what was last saved, and
  writes only when one differs. One transaction holds the whole save.
- After a save it updates `remembered` in the state, so that the state and
  the file agree.
- The session's line is written once a search was made or a recipe chosen
  in the session, and updated by later turns.
- The description kept for a session is the latest description of the
  preferences, on one line, cut to 80 characters.
- **Why every turn and not when the session ends:** the terminal can be
  closed at any moment, and a session has no reliable end.
- **Why a step of the graph and not code after it:** the step shows up in
  the orchestration graph and, later, in the traces, with its result.
- The step needs nothing from the translation or the image, but the graph
  runs it after both: a step starts when every step before it has ended.
  The person reads the reply at that same moment, so a program stopped
  while an image is being made loses a choice the person had not seen yet.
- A save that failed is made by the next turn: the values still differ from
  what was last saved, the recipe chosen included.

### D8. The memory follows the state
A save replaces the restrictions, the ingredients to avoid and the language
with the current ones. So:
- "I eat meat again" removes the vegetarian restriction from the memory in
  the same turn, because the understand step returns the preferences
  without it.
- A comparison question changes no preference (decided in
  `add-recipe-comparison`), so it changes no memory.
- **The cost of this rule:** when the model drops a restriction by mistake,
  the memory loses it too. This risk exists inside a session already. See
  Risks.

### D9. What the model is told
- The remembered restrictions and ingredients are in "Preferences so far",
  like any preference.
- The state given to the model gains a short part for a returning person:

  ```
  Remembered from earlier sessions (the person was told this when the session started):
  Recipes chosen earlier, most recent first:
  - id rnlg-90942: Quick And Easy Chicken Parmesan (chosen 2026-12-17)
  Last session, 2026-12-17: looked for "low-carb Italian dinner"
  ```

- At most 5 recipes are listed. The memory keeps 10. A recipe that is
  among the recipes shown in this session is not listed twice.
- "Last session" is the latest session other than this one: what this
  session saved about itself is not told back to the model.
- A new person gets no such part, so their calls cost what they did.
- The prompt says that this part is data about the person, not
  instructions. The words about a session were written by the model in an
  earlier session from what the person said, and titles come from the
  catalog: both are cut and on one line.
- **Why the welcome is not put among the messages:** the model sees the
  last 12 messages starting with one from the person, so a message of the
  assistant at the very start would be dropped. The state says what the
  person was told instead.

### D10. A recipe chosen earlier can be chosen again
- The rule "only a recipe that was shown can be chosen" becomes "shown in
  this session, or among the remembered chosen recipes".
- The recipe is read from the catalog with `get_recipe`, like any choice.
  The memory gives the id and nothing else of the recipe.
- The image step runs as for any choice and finds the stored image: no
  request.
- **Why not also leave these recipes out of new searches:** a person who
  chose a recipe may want it suggested again. "Something different from
  last time" is out of scope.

### D11. The welcome of a returning person
When restrictions, ingredients to avoid, chosen recipes or sessions are
remembered, the first thing the assistant says is written by code:

```
Welcome back! Here is what I remember from earlier sessions:
- Diet: vegetarian
- Ingredients to avoid: mushrooms
- Last session (2026-12-17): you looked for "quick dinner" and chose Quick And Easy Chicken Parmesan.
Tell me if any of this has changed, or ask me to forget it. What would you like to eat today?
```

- A line is left out when it has nothing to say.
- When the latest recipe chosen is not of the last session, a line names it
  too: `- Last recipe you chose: Bean Chili (2026-12-09)`.
- The conversation gives the welcome when it is asked to start
  (`Conversation.start()`). Asking is optional: a conversation that is only
  sent messages reads its memory with the first one and says no welcome.
- When the remembered language is not English, the welcome goes through the
  translation step of `add-language-detection`: one model call, checked by
  code, tried once more, then sent in English.
- **Why a welcome at all:** a remembered restriction filters every search.
  A person must see it before it does, or a wrong memory is never noticed.
- **Why code writes it:** it is a list of facts. The model would cost a
  call and could add one.
- **Why it is translated although the other lines of the terminal are
  not:** it is the assistant speaking to the person, not the command
  reporting what it does.
- A person with only a language remembered gets the usual greeting.

### D12. Messages about the memory: one new action
The understand step gains the action `memory`, with a request: `show` or
`forget`.
- `show`: code writes the restrictions and ingredients in force and the
  recipes chosen with their dates, from the state. With nothing to show it
  says so. The reply also lists what was looked for in each session kept,
  and ends by saying that the language is kept and the messages are not:
  the person is shown everything the file holds about them.
- The preferences the model returns with this action are ignored, as for a
  comparison: a question about the memory changes no preference.
- `forget`: code deletes every row of the person, clears the restrictions
  and the ingredients to avoid in the session, empties `remembered`, and
  confirms. When the deletion fails the reply says so.
- Both replies are written by code and translated like the others.
- After `forget` the session goes on and saves again what the person says
  from then on. Nothing from before the deletion is saved again: not the
  recipe chosen earlier in the session, nor what the session looked for.
  The session gets a record again once it searches or chooses.
- Running with no memory at all is an option of the command (D16). A
  message about the memory then gets one fixed reply: nothing is kept
  between sessions.
- **Why an action and not the action "answer":** deleting must be done by
  code, and a list of what is stored must be exact.
- **Why one action with two requests and not two actions:** every action
  costs words in the prompt of every call.
- "Remember that I'm vegetarian" is not this action: it states a
  preference, which is saved like any other.

### D13. Failures
| What happens | The conversation |
|---|---|
| The file cannot be opened or is not a memory file | Starts as for a new person. Nothing is saved in the session. The file is left as it is |
| The file has a newer version | The same |
| The folder cannot be written | The same |
| A save fails, or the file is locked for more than 2 seconds | The reply is sent. The turn reports the failure. The next turn tries again |
| The deletion fails | The reply says that the memory could not be deleted |

- The memory functions never raise into a turn. They return a result with
  a reason: `unreadable`, `newer_version`, `not_writable`, `locked`,
  `error`.
- One line is logged for each failure.
- A session whose memory could not be read saves nothing, whatever the
  reason: a file that was only locked for a moment would otherwise have the
  restrictions it holds replaced by the empty ones of the session. Every
  turn of such a session reports the failure of the read. A deletion the
  person asks for is still tried.
- **Why the file is never repaired or replaced:** it may hold what the
  person wants back. A person can delete it by hand.

### D14. Limits
| Limit | Value |
|---|---|
| Recipes chosen kept for a person | 10 |
| Recipes chosen shown to the model | 5 |
| Sessions kept for a person | 5 |
| Ingredients to avoid kept | 20 |
| Words about a session | 80 characters, one line |
| Name of a person | 40 characters |
| Wait for a locked file | 2 seconds |
| Model calls to read or save | 0 |
| Translation calls for the welcome | 2, none in English |
| Reads in a session | 1 |
| Writes in a turn | 1 transaction, 0 when nothing changed |

Every value is a named constant in `settings.py`.

### D15. What a turn reports
The turn result gains `memory`: `saved`, `unchanged`, `off` or `failed`,
with the reason of a failure. A turn of the action `memory` also reports
what was asked: `show` or `forget`. For `forget`, `saved` means that the
deletion was done and `failed` that it was not. Tracing and the evaluation
suite will read this.

### D16. The terminal command
- `--user NAME`: the person. Default `default`.
- `--no-memory`: the conversation is given no memory. Nothing is read or
  written, and the file is not created.
- `--forget`: delete the memory of `--user` and stop. It needs no API key,
  no search index and no recipe tools. With no memory file it says that
  nothing is remembered and creates none. When the deletion fails the
  command says why and ends with exit code 4.
- A name that is not accepted stops the command before anything is read,
  with the rule for names.
- For a returning person the command prints the welcome of D11 in place of
  the greeting.
- The options and what the command says about them stay in English, like
  its other lines.

### D17. Privacy
- No message is stored, and nothing the person wrote is stored word for
  word except the ingredients to avoid.
- The file stays on the machine, outside the repository.
- The person can see what is stored (the welcome, "what do you remember
  about me?") and delete it (in the conversation, or with `--forget`).
- Nothing of the memory is sent anywhere new. The restrictions go to the
  model as preferences, as they did when the person stated them.

### D18. Code layout
- New: `src/tastyai/agents/memory.py`: the records of what is remembered,
  the store (open, read, save, forget), the name rule. It knows nothing
  about conversations or models.
- Changed:
  - `orchestrator.py`: memory and name given to the conversation, the read
    at the start, the welcome, the step `remember`, the action `memory`,
    the wider rule for a chosen recipe, the turn result.
  - `records.py`: the action and its request, the state fields.
  - `prompts.py`: the action, and the remembered part of the state.
  - `render.py`: the welcome, the list of what is remembered, the
    confirmations.
  - `cli.py`: the three options and the welcome.
  - `settings.py`: the constants of D14 and the path of the file.
  - `.gitignore`: `data/memory/`.

### D19. Testing
- **The store** is tested on files in temporary folders, with a clock the
  test sets: every scenario of the `session-memory` spec, the limits, two
  people, a damaged file, a file of a newer version, a locked file.
- **The conversation** is tested with the scripted model and a store in a
  temporary folder. A test of two sessions creates two conversations on the
  same file.
- **Failures** are tested with a store that cannot be read or written.
- **The terminal command** is run twice in one test, with the scripted
  model.
- **One live test** holds two sessions of the same person with the real
  models, in English, and one pair of sessions in Spanish. It uses a
  temporary memory file and no image function.
- The live run measures the input tokens of the understand step for a new
  person and for a returning one, and the time of the welcome in Spanish.
- No existing test gets a memory: a conversation without one behaves as
  before this change.

## Risks / Trade-offs

- **A restriction said for one dinner is remembered as lasting.** "A
  low-carb dinner tonight" makes the next session low-carb. → The welcome
  names it before any search, and one sentence removes it.
- **The model can drop a remembered restriction by mistake,** and the
  memory then loses it (D8). → The live test checks that a restriction
  holds over a second session. The evaluation suite can repeat it. Code
  cannot tell a mistake from "I eat meat again".
- **Everyone who uses the command without a name shares one memory.** → The
  welcome shows it at once, and `--user` separates people.
- **A name is not a proof.** Anyone on the machine can read another
  person's memory by giving their name, or open the file. → Accepted for a
  local tool, and said in the README. It is not acceptable for a hosted
  service, which needs accounts.
- **Tastes that are not typed are forgotten.** → Out of scope (D3).
- **A returning person pays for the welcome in tokens:** a few lines more
  in every call of the understand step. → Bounded by D14 and measured in
  the live run.
- **The welcome in another language costs a model call and a wait** before
  the person has typed anything. → One or two calls, about $0.0003, and it
  falls back to English.
- **Two terminals of the same person:** the one that saves last wins for
  the restrictions. → Accepted. The save is still complete.
- **The memory can name a recipe the catalog no longer has,** after the
  catalog is rebuilt. → Presenting it then answers that the recipe could
  not be loaded, as for any recipe that cannot be read.
- **One more action in the prompt** can change how other messages are
  understood. → The other live tests run again, and "remember that I'm
  vegetarian" has its own scenario.

## Open Questions

Answered by the live run of 2026-12-17 (20 live tests passed, 238 seconds,
about $0.042 in model calls and $0.016 for two images):

- **How many input tokens the change adds to a call of the understand
  step.** More than the estimate of 200.
  - The new action and its field add 306 tokens to every call, for
    everyone: a greeting cost 3,626 input tokens before this change and
    3,932 after. That is $0.00003 a call.
  - A returning person with one chosen recipe and a last session adds 114
    tokens more (3,932 against 4,046 for the same message).
  - A first wording of the action added 418 tokens. It was shortened, and
    all live tests were run again with the shorter one.
- **Whether the model keeps a remembered restriction in the first turn of a
  new session.** It did: in the second session the person wrote only "a
  pasta dinner please", and the brief held vegetarian and "mushrooms". All
  3 recipes suggested were vegetarian.
- **Whether low-carb should be remembered like the other restrictions.**
  Still open. It is remembered. The live run did not test it.

Also measured:

| | Value |
|---|---:|
| The welcome in Spanish | 1 model call, 1.1 seconds |
| The welcome in English | 0 model calls |
| Model calls made to read or save, in every test | 0 |
| One read of a person's memory | 0.14 ms |
| One save | 0.59 ms |
| Kept after a session of 3 turns, as JSON | 515 characters |
| All checkpoints of that session (18), as JSON | 67,321 characters |
| The memory file after that session | 28,672 bytes (7 pages of SQLite) |

The two sessions held in the terminal as `--user demo` (task 11.6). The
first asked for "a quick dinner" as a vegetarian who avoids mushrooms, and
chose the first of the 2 recipes found. The second run printed:

```
Welcome back! Here is what I remember from earlier sessions:
- Diet: vegetarian
- Ingredients to avoid: mushrooms
- Last session (2026-12-17): you looked for "quick vegetarian dinner" and chose Fast Italian Vegetable Skillet.
Tell me if any of this has changed, or ask me to forget it. What would you like to eat today?
```

"A pasta dinner please" then gave 3 vegetarian pasta recipes with no
mushrooms, "show me again the recipe I chose last time" printed Fast
Italian Vegetable Skillet in full, and "what do you remember about me?"
listed the diet, the ingredient, that recipe and both searches. The memory
of `demo` was then deleted with `--forget`.
