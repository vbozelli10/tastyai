# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **A turn is a LangGraph graph with a fixed shape:** understand, then one
  of respond, search, present, compare or memory, then localize and
  remember. `present` also starts illustrate, which runs beside localize.
  The search agent is a second, smaller graph that the step search starts:
  model, tools, model, ... until it submits or reaches its step limit.
- **Every call goes through one place.**

  | What | The one place | Where |
  |---|---|---|
  | A model call | `call_model` | `llm.py` |
  | A tool call | `RecipeTools.call` | `tools.py` |
  | An image | `Illustrator.__call__` | `image.py` |
  | A step of the turn | a node of the graph | `orchestrator.py` |
  | A run of the search agent | `SearchAgent.run` | `search_agent.py` |

- **Each model call has a label already:** `orchestrator-understand`,
  `orchestrator-reply`, `orchestrator-compare-reply`,
  `orchestrator-translate` and `search-agent`. The log uses it.
- **What a turn reports today:** the model calls of the orchestrator (at
  most 3), the translation calls apart, the search runs, the image result
  with its cost, the memory status. The calls of the search agent, the
  tokens and the cost of model calls are not reported.
- **The image request is not a LangChain call.** It is one HTTP request made
  with `httpx`. Its answer reports its cost, and the code reads it.
- **The recipe tools run in another process,** the recipes MCP server,
  started by the terminal command. The agents talk to it over standard
  input and output.
- **The models are reached through OpenRouter** with `ChatOpenAI`. The
  answer holds the usage OpenRouter reports. The model names have the form
  `anthropic/claude-haiku-5.5`.
- **LangFuse, as its documentation says on 2026-12-17:**
  - The Python package is `langfuse` 5.3. It is built on OpenTelemetry and
    needs Python 3.11 or later.
  - It reads `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and
    `LANGFUSE_BASE_URL`. The hosted service is at
    `https://cloud.langfuse.com` (EU, the default) and
    `https://us.cloud.langfuse.com` (US).
  - It has a callback handler for LangChain and LangGraph, and functions to
    open observations by hand, each with a type: span, generation, agent,
    tool, chain and others. A generation takes a model, usage and cost.
  - It shows a trace as a graph in two cases: the trace comes from its
    LangGraph integration, or it holds an observation of a type other than
    span, event and generation.
  - A cost is either sent with the generation or worked out by LangFuse from
    the tokens and a price it has for the model. A cost that is sent wins.
  - It recognizes a usage in the OpenAI form only when the usage holds no
    other key. Its documentation gives a gateway that adds a `cost` key as
    the example of a usage it does not recognize.
  - The package states that its own errors are caught and logged, and that
    it sends in the background.
  - The free plan of the hosted service: 50,000 units a month (a trace, an
    observation or a score is one unit), data of the last 30 days, 2 users.
- **This machine has no Docker,** so LangFuse cannot run on it.
- **The tests must cost nothing and reach no service.** 676 tests run today
  with a scripted model.

## Goals / Non-Goals

**Goals:**
- Each interaction can be inspected as one trace: its steps, the calls under
  each step, and for each call its tokens, cost and time.
- The loop of the search agent can be followed call by call.
- The tracing service shows a session as a list of turns and a turn as a
  graph, which is what the demo video must show.
- A turn reports what it used whether or not it is traced, so that the
  evaluation suite can check cost and calls without the tracing service.
- Tracing can be switched off, can leave out the texts, and can never break
  or slow a conversation.

**Non-Goals:**
- The evaluation suite and scores on traces.
- Tracing inside the recipes MCP server.
- Tracing the data pipeline.
- Prompts managed in the tracing service, sampling and alerts.
- Running the tracing service on this machine.

## Decisions

### D1. One trace for each turn, one session for each conversation
| In the assistant | In the tracing service |
|---|---|
| A session (one run of a conversation) | A session, by the session id the conversation already has |
| A turn (one message and its reply) | A trace named `turn` |
| The start of a session, when it read the memory or called a model | A trace named `session-start` |

- The input of a turn's trace is the message. Its output is the reply the
  person read.
- **Why a turn and not a session:** a trace is what the service measures:
  its time, its cost, its graph. A turn is the unit that has a time the
  person waits for and a cost that the design limits. The service groups
  traces by session, so the conversation is still read in one place.
- **Why the start of a session is a trace of its own:** the reading of the
  memory and the translation of the welcome happen before any message.
  Putting them into the first turn would make that turn look slower and
  dearer than it was.

### D2. Record by hand at the five places. The LangChain callback handler is not used
Each of the five places of the Context opens a record when its work starts
and closes it when the work ends.

| | By hand, at the five places | The callback handler of LangFuse |
|---|---|---|
| Model calls | Recorded, with the label as name | Recorded, named `ChatOpenAI` |
| Tool calls over MCP | Recorded | Not seen: they are not LangChain tools |
| The image request | Recorded | Not seen: it is not a LangChain call |
| Tokens | Read from the answer by our code | Read by the handler. OpenRouter's usage holds a `cost` key, the case LangFuse documents as not recognized |
| Cost | The one OpenRouter reports, sent with the call | Worked out by LangFuse from a price it must have for `anthropic/claude-haiku-5.5` |
| Steps of the graph | Recorded, by wrapping each node | Recorded |
| Can be tested without the service | Yes: the record is ours | Only by reading what the handler sent |
| Code to write | One module, and a few lines at five places | Two lines |

- **Why not the handler:** it would cover the steps and the model calls,
  and leave the tool calls and the image to be recorded by hand anyway. The
  cost would depend on prices kept in the LangFuse project. And using both
  would record every model call twice.
- **Why not both, the handler for the steps and our code for the rest:**
  the handler cannot be told to leave the model calls out.
- **What this gives up:** the handler follows LangGraph by itself. A node
  added later must be wrapped, or it is missing from the trace. A test
  checks that every node of both graphs is recorded.

### D3. The shape of a trace
```
turn                                  the message -> the reply
├─ understand
│   └─ orchestrator-understand        model call (a second one when it was tried again)
├─ search
│   ├─ search-agent-run               the brief -> the result
│   │   ├─ search-agent               model call
│   │   ├─ search_recipes             tool call
│   │   ├─ search-agent               model call
│   │   └─ get_recipe                 tool call (the check of a submitted recipe)
│   └─ orchestrator-reply             model call
├─ localize
│   └─ orchestrator-translate         model call, only when a reply is translated
└─ remember
```
A turn in which a recipe is chosen has `present` (with the tool call
`get_recipe`), `localize`, `illustrate` (with `recipe-image`) and
`remember`. A comparison has `compare` (with `compare_recipes` or
`get_recipe`, and `orchestrator-compare-reply`).

| Record | Name | Type in LangFuse |
|---|---|---|
| The turn | `turn` | agent |
| A step | The name of the node | chain |
| A run of the search agent | `search-agent-run` | agent |
| A model call | Its label | generation |
| A tool call | The name of the tool | tool |
| The image of a recipe | `recipe-image` | generation |
| The reading of the memory at the start | `read-memory` | span |

- The nodes of the search agent's own graph (model, tools, finish) are not
  recorded as steps. Each holds exactly the calls recorded under the run,
  so they would add three names and no information.
- The run is named `search-agent-run` and its model calls `search-agent`,
  so that the graph of the service shows two nodes and not one that points
  to itself.
- **Why these types:** the service draws a graph for a trace that holds
  types other than span and generation (see Context). Agent, chain and tool
  are the three that say what the records are.

### D4. One recorder, which always measures, and one place that sends
- A module `tracing.py` holds a **record of the turn** in the memory of the
  process: a tree of records, each with its kind, name, start, seconds,
  status, input, output and, for a call, its model, tokens and cost.
- The record is always built, with tracing on or off. The numbers a turn
  reports (D7) are read from it.
- A **sink** receives each record when it opens and when it closes. There
  are two:
  - the LangFuse sink, which opens and closes the matching observation in
    the LangFuse package,
  - no sink: nothing is sent. The tests read the record itself.
- The five places find the record of the running turn through a context
  variable. `Conversation.send` sets it before the graph runs. LangGraph
  copies the context into each node, also into the two that run side by
  side, and into the graph of the search agent.
- A call made outside a turn (a test of the search agent alone) finds no
  record and is not recorded. A test that wants one opens a record itself.
- **Why a context variable and not a parameter:** the record would have to
  pass through the signatures of the orchestrator, the search agent, the
  translation, the tools and the image function. The context variable is
  also how OpenTelemetry, under LangFuse, knows which observation is open.
- **Why the record is ours and not only LangFuse's:** the usage of a turn
  must be known with tracing off, the tests must read a trace without a
  service, and the evaluation suite will check turns from it.
- **Why records are sent as they open and close, and not all at the end:**
  the service takes its times from when an observation is opened and
  closed. A turn that is stopped half way still leaves what it did.

### D5. What each record holds
| Record | Input | Output | Also |
|---|---|---|---|
| The turn | The message | The reply | The totals of D7, the action, the language, the image status, the memory status |
| understand | — | The action, the language, the preferences | |
| search | — | The outcome and the ids of the recipes found | |
| present, compare | — | The ids of the recipes | The aspect of a comparison |
| localize | — | Whether the reply was translated | The number of translation calls |
| illustrate | — | The image status | |
| remember, memory | — | The memory status and the reason of a failure | The request (show or forget) |
| A run of the search agent | The brief | The outcome, the ids, what was loosened | Steps taken, tool calls |
| A model call | The messages sent | The text and the tool calls of the answer | Model, input tokens, output tokens, cost, the finish reason, the error of a failed call |
| A tool call | The arguments | The result as the tool returned it | Succeeded, tool error or failed; the error message |
| The image | The description sent | The path of the file | Model, requests made, cost, generated, reused or failed, the reason |
| read-memory | The name of the person | What was found: how many restrictions, ingredients, recipes, sessions | The reason when it could not be read |

- The system prompt is part of the messages of each model call (5,800
  characters for the understand step, before the conversation state). It is
  recorded with every call, as it is sent to the model: it is what a reader
  of the trace needs to see why the model answered as it did.
- The definitions of the tools a model is given are not recorded. They are
  the same in every call and are in the code. The input tokens include
  them.
- A failed record is marked as an error, with the message.

### D6. Tokens and cost come from the answer
- Input and output tokens are the ones in the usage of the answer.
- The cost is the one OpenRouter reports in the usage of the answer, in US
  dollars. It is sent to LangFuse with the call, so LangFuse does not work
  one out.
- When an answer reports no cost, the cost of the call is unknown. The
  total of the turn is the sum of the known costs and is marked as
  incomplete. The image function already works this way.
- A failed call has no tokens and no cost. It counts as a call.
- **Why no price list in the code:** a price changes without the code
  changing, and the model can be changed in configuration. The service that
  charges is the one that knows what it charged.
- **Why not let LangFuse work out the cost:** it needs a price for each
  model name of OpenRouter in the project, entered by hand, and it would
  not know what an image costs.

### D7. What a turn reports
| Field | Holds |
|---|---|
| `usage.model_calls` | Every model call of the turn: the orchestrator's, the search agent's, the translation's; failed attempts included |
| `usage.input_tokens`, `usage.output_tokens` | The sums over those calls |
| `usage.cost_usd` | The sum of the known costs, the image included |
| `usage.cost_complete` | False when a call reported no cost |
| `usage.tool_calls` | The calls of recipe tools, the orchestrator's included |
| `usage.image_requests` | The requests made to the image service |
| `usage.seconds` | From the message to the reply |
| `trace.status` | `on`, `off` or `failed` |
| `trace.reason` | Why it is off or failed (D10, D11) |
| `trace.trace_id` | The id of the trace in the tracing service, when on |

- The fields a turn has today (`model_calls`, `translation_calls`,
  `search_runs`, `image`, `memory`) keep their meaning. `model_calls` stays
  the count of the orchestrator's own calls, which the limit of 3 is about.
- The welcome reports its usage the same way.
- The evaluation suite will use `trace_id` to attach a score to a trace.

### D8. Session, person and labels
- The session id of the trace is the session id of the conversation: 32
  characters, letters and digits. LangFuse accepts up to 200.
- The person's name is sent as the user of the trace when the conversation
  has a memory. Without a memory there is no person, and no user is sent.
- Every trace carries the tag `tastyai`. The live test adds `live-test`.
- The environment of a trace is left to the LangFuse package, which reads
  `LANGFUSE_TRACING_ENVIRONMENT`.

### D9. What is sent, and what never is
- With tracing on, everything of D5 is sent. The person's messages, the
  restrictions that are remembered (they are part of the prompt) and the
  name given with `--user` leave the machine.
- `TASTYAI_TRACE_CONTENT=off` leaves the content out:

  | Kept | Left out |
  |---|---|
  | Names of steps and calls, kinds, statuses | Messages, prompts, replies |
  | Models, tokens, cost, seconds | Tool arguments and results |
  | The action, the language, counts | The description of the image, its path |
  | The session id | The person's name, the brief, the preferences |

- The content is left out in the recorder, before the sink. So a sink
  cannot send what it was never given.
- An API key is never part of what is recorded: the records hold messages,
  arguments and results, never a request or its headers. A test searches
  every field of a recorded turn for the keys.
- A text longer than 20,000 characters is cut and marked `[cut]`. The
  limit is far above a system prompt (5,800 characters) and the longest
  reply that is translated (6,000). It is there for a tool result or a
  recipe of unusual length.
- **Why content is on by default:** a trace without the messages cannot
  answer "why did it suggest this?", which is what tracing is for here. The
  same texts already go to the model service.
- **Why the name is sent as it is:** it is a label the person typed to tell
  sessions apart, and the service lists traces by it. Whoever needs it kept
  private switches the content off.

### D10. Tracing is on when both keys are set and accepted
| Situation | Tracing | Reason reported |
|---|---|---|
| Both keys set, the service accepts them | On | |
| No key set | Off | `no_keys` |
| One key set | Off | `missing_key`, with the name of the variable |
| `--no-tracing` | Off | `switched_off` |
| The service refuses the keys | Off | `rejected` |
| The service does not answer in 5 seconds | Off | `unreachable` |

- The keys are checked once, when the session starts. The terminal command
  makes the check while the recipe tools start (about 10 seconds), so it
  adds no waiting.
- **Why check at all:** without it, wrong keys are found only by looking at
  an empty project after the session, which is too late for a demo.
- **Why off, and not a stop, when the keys are wrong:** tracing is not what
  the person came for.
- A session that started traced stays traced. A session that started
  without tracing stays without: the check is not repeated.

### D11. Failures
| What happens | The conversation |
|---|---|
| The LangFuse package raises while a record is opened or closed | The step runs on. One line is logged. The turn reports `failed` with the reason `error`. Nothing more is sent for that turn |
| The service stops answering during a session | Nothing changes for the person. The package keeps trying in the background and drops what it cannot send |
| The recorder itself raises | The same as the first row: every call into it from the five places is guarded |
| The service cannot be reached when the command ends | The command ends after at most 10 seconds |

- The record in memory is built before the sink is called, so the usage of
  a turn is reported also when sending failed.
- A turn never waits for the service: the package sends from a background
  thread.

### D12. Sending before the end
- When the conversation ends, the command asks the package to send what is
  waiting, and waits at most 10 seconds. It does so when the person types
  "exit", at the end of the input and after an interruption from the
  keyboard.
- The wait is made in a thread with a time limit of our own, whatever the
  package does.

### D13. The recipes MCP server is seen from the outside
- A tool call is recorded where it is made, in `RecipeTools.call`: its
  arguments, its result and its time. The time includes the embedding of
  the query and the search in the index.
- **Why not trace inside the server:** it would need the trace id to travel
  in each tool call and the server to hold the keys. The server would then
  no longer be a plain MCP server that any client can use. Its log already
  has the time of each tool.

### D14. The terminal command
| Option or event | What the command does |
|---|---|
| Tracing is on | Prints `Tracing this session in LangFuse: session <id>` before the greeting |
| Keys set and tracing off (D10) | Prints one line: `Tracing is off: <why>` |
| No key set, or `--no-tracing` | Prints nothing about tracing |
| `--metrics` | Prints one line after each reply, and one at the end |

A line of `--metrics`:
```
[4.2 s | 5 model calls | 9,120 input and 410 output tokens | $0.0011 | 2 tool calls]
```
The line at the end gives the same for the session, with the number of
turns. An incomplete cost is written `at least $0.0011`. An image adds `1
image request` to the line.

- The lines are in English, like the other lines the command prints itself.
- No new exit code: tracing never stops the command.

### D15. Settings and limits
| Setting | Value |
|---|---|
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Set by the person in `.env`. Both are needed |
| `LANGFUSE_BASE_URL` | Optional. Without it the package uses the EU service |
| `TASTYAI_TRACE_CONTENT` | `on` (default) or `off` |
| Time to check the keys | 5 seconds |
| Time to send at the end | 10 seconds |
| Longest text recorded | 20,000 characters |

- `.env.example` gains the four variables, with empty values.
- The package is a normal dependency, `langfuse>=5.3`, not an optional one:
  one way to install, and the import is made only when tracing is on.
- Estimated units in the hosted service:

  | Turn | Units (the trace and its observations) |
  |---|---:|
  | A direct answer | about 6 |
  | A search | about 16 |
  | A comparison | about 8 |
  | A chosen recipe, translated, with its image | about 10 |

  The demo conversation of four messages is about 45 units. The free plan
  allows 50,000 a month.

### D16. Code layout
| File | Change |
|---|---|
| `agents/tracing.py` (new) | The record of a turn, the usage, the context variable, the LangFuse sink, the check of the keys, the sending at the end |
| `agents/llm.py` | `call_model` records each attempt with its tokens and cost |
| `agents/tools.py` | `RecipeTools.call` records each tool call |
| `agents/image.py` | The image function records the image |
| `agents/search_agent.py` | `run` records the run |
| `agents/orchestrator.py` | Each node is wrapped to record its step; `send` and `start` open the record and report usage and trace |
| `agents/cli.py` | The check of the keys, the two options, the lines, the sending at the end |
| `data/settings.py` | The constants of D15 |

- `tracing.py` is the only file that imports the LangFuse package.

### D17. Testing
- **The record itself** is what most tests read: a scripted conversation is
  held with no sink, and the test checks the tree of each turn. These tests
  need no key and no network.
- **The LangFuse sink** is tested against a stand-in for the service: a
  small HTTP server on this machine that the package is pointed at with
  `LANGFUSE_BASE_URL`. It accepts, refuses the keys, answers slowly or is
  closed, as the test needs. Nothing leaves the machine.
- **No test traces by accident.** A developer has the real keys in `.env`.
  The terminal command, when a test gives it its models, traces only when
  the test also gives it something to trace with. The image function has
  the same rule today.
- **One live test** sends one turn to the real service and reads the trace
  back by its id through the service's API, waiting up to 60 seconds for
  it. It runs with `--live` and is skipped when the keys of the tracing
  service are not set.
- **By hand:** the demo conversation is held in the terminal with tracing
  on, and the session, the graph of a search turn and the cost are looked
  at in the service. What was seen is written into this file.
- The 676 tests that exist must pass unchanged: a conversation that is
  given nothing to trace with behaves as before.

## Risks / Trade-offs

- **A node added later is not traced until it is wrapped.** → One test
  compares the nodes of both graphs with the steps recorded.
- **The graph of the service is drawn from our records, not from
  LangGraph.** It may look different from the graph in the code, or not be
  drawn at all. → Checked by hand in the first live task. The fallback is
  under Open Questions.
- **The LangFuse package is new to the project and moves fast** (two major
  versions in 2026). → Only `tracing.py` imports it, behind a sink of four
  functions.
- **Traces hold what the person wrote and are kept by a third party.** →
  Off unless the keys are set; `TASTYAI_TRACE_CONTENT=off`; said in the
  README.
- **The cost depends on OpenRouter reporting it.** When it does not, the
  cost is unknown and not guessed. → The total says it is incomplete.
- **The context variable must reach every node.** A step run in a thread or
  a task that does not copy the context would record nothing, silently. →
  The test of the tree fails when a call is missing under its step.
- **The check of the keys can fail for a slow network** and switch tracing
  off for a whole session. → One line says so before the first message;
  the person can start again.
- **The free plan shows 30 days of data.** → Enough for the demo. Said in
  the README.
- **A traced turn does a little more work.** → Measured in the live run.
  The scenario allows 0.1 seconds.

## Migration Plan

- Without the keys nothing changes: no request, no new line in the
  terminal, the same replies. The change can be merged before anyone has an
  account.
- To start tracing, the person creates a LangFuse Cloud project and writes
  its two keys into `.env`.
- To go back: remove the keys, or run with `--no-tracing`.

## Open Questions

To be answered in the live run, with the real service:

- **Does the service draw the graph for records made by hand?** The
  documentation says it does for the types used in D3. If it does not: the
  callback handler of LangFuse is added for the steps of the two graphs
  only, and the model calls stay ours. That needs a way to keep the handler
  from recording model calls, which D2 found none for; the question is then
  reopened with the user.
- **Does the answer of OpenRouter, as `ChatOpenAI` returns it, hold the
  cost?** The image API does. If the chat API does not by default, the
  request asks for it (`usage: {include: true}`).
- **Does LangFuse show a cost that is sent for a model it has no price
  for?** Expected yes: a cost that is sent wins.
- **What does the check of the keys do for wrong keys:** return false or
  raise? The documentation shows both. Both are handled as `rejected`.

Answered in the live run (2026-12-17, LangFuse Cloud, US region, langfuse 5.3.0):

- **The cost is in the answer.** One real call through `ChatOpenAI` to
  `anthropic/claude-haiku-5.5` returned `response_metadata["token_usage"]["cost"]`
  (3.9e-06 for 14 input and 5 output tokens) with no change to the request.
  `usage: {include: true}` is not needed.
- **LangFuse shows the cost that is sent.** A turn read back by its id had
  `total_cost` 0.0005418 on its model call, the cost OpenRouter reported, for
  3,938 input and 296 output tokens. The image of the image model, for which
  LangFuse has no price, showed its $0.008.
- **The service draws the graph for records made by hand.** The trace of
  the search turn has a Graph view (LangFuse v4.100.0). In its default,
  aggregated mode it shows, in the order they ran: `__start__`, `turn`
  (agent), `understand` (chain), `orchestrator-understand` (generation),
  `search` (chain), `search-agent-run` (agent), `search-agent` (generation,
  its two calls drawn as one node, "2/2") with the tool `search_recipes`
  branching off it, `orchestrator-reply`, `localize`,
  `orchestrator-translate`, `remember`, `__end__`. The fallback of adding
  the callback handler is not needed. The Tree view shows the nesting of D3
  with the time and cost of each record.
- **The check of the keys** took 1.2 seconds. It runs while the recipe tools
  start (about 10 seconds), so it adds nothing to the start.
- **Time tracing adds to a turn:** none that can be measured. With the
  scripted model, the median of five turns was 4.5 ms without tracing and
  3.9 ms traced on the real service: the spans are sent in the background.
  Sending what was waiting at the end took 0.31 seconds.
- **The content can be left out.** A turn with `TASTYAI_TRACE_CONTENT=off`,
  read back, held neither the message nor the reply nor the person's name.
- **The demo conversation in Spanish** (a low-carb Italian dinner,
  something quicker, which of the first two has fewer calories, the first
  one), with `--metrics`:
  ```
  Tracing this session in LangFuse: session 2863b32f86b34e35a408306d52e7d436
  [8.0 s | 5 model calls | 12,957 input and 1,045 output tokens | $0.0018 | 1 tool call]
  [7.4 s | 5 model calls | 13,717 input and 1,114 output tokens | $0.0019 | 1 tool call]
  [3.3 s | 3 model calls | 6,974 input and 561 output tokens | $0.0010 | 1 tool call]
  [9.0 s | 3 model calls | 8,981 input and 2,184 output tokens | $0.0100 | 1 tool call | 1 image request]
  [session: 4 turns | 27.6 s | 16 model calls | 42,629 input and 4,904 output tokens | $0.0147 | 4 tool calls | 1 image request]
  ```
  LangFuse held one session with four traces, and the trace of the choice
  held `recipe-image` with its cost of $0.008. The tokens and the cost of
  each trace in LangFuse were the ones the line printed.
- **Units:** the same conversation, run again after the fix below, used 48
  units (4 traces and 44 observations), against the estimate of 45. A
  search turn is 12 observations, a comparison 9, a choice 11. The free plan's
  50,000 units a month hold about 4,000 such turns.
- **All live tests:** 22 of 23 passed in the first run. The demo
  conversation in Spanish failed once because both translations of one reply
  were refused by the check, so the reply was sent in English, as designed;
  it passed when run again. Every turn of the tests that are given nothing
  to trace with reported tracing off, `not_set` (39 turns and 3 starts); the
  7 turns of the tracing tests reported it on.
- **Found in the live run: every tool call was recorded twice.** The MCP
  client makes its own OpenTelemetry span for each tool call, with
  `gen_ai.*` attributes, and the package sends such spans by default. It
  appeared in LangFuse under ours, with the same name. The sink now gives
  the package `should_export_span=is_langfuse_span`, so only the records of
  `tracing.py` are sent, which is what D2 decided. A test makes such a span
  inside a record and checks it is not sent.
- **Wrong keys raise.** With version 5.3.0 and a stand-in that answers 401,
  `auth_check()` raises `UnauthorizedError` with `status_code` 401: handled as
  `rejected`. A service that cannot be reached raises another error: handled
  as `unreachable`.
- **How many units the demo conversation uses,** against the estimate of
  45.
- **How much time tracing adds to a turn,** measured with the scripted
  model and the real service.
