# Proposal

## Why

What a turn did can be read today only from log lines. `--verbose` prints one
line for each model call with its tokens and one for each image request with
its cost. Nothing shows the turn as a whole: which steps ran, which call
belongs to which step, what the search agent asked the tools, how long each
part took and what the turn cost.

The assignment asks for more: "your system must be instrumented so that each
interaction can be inspected as traces rather than ad hoc logs". The demo
video must show "metrics of token usage and cost, latency, orchestration
graph" in the observability tool. The evaluation suite, the next change,
needs the same record of a turn to check it.

Four things shape this change:

- **Every call already goes through one place.** Each model call goes
  through one function, each tool call through one method, each image
  request through one object, and each step of a turn is a node of a graph.
  Five places are enough to record everything.
- **The numbers the assistant reports today are incomplete.** A turn reports
  the model calls of the orchestrator, and separately those of translation.
  The calls of the search agent, the tokens and the cost are only in the
  log. The cost of a model call is not read at all.
- **Part of the work is not made with LangChain.** The image request is a
  plain HTTP request, and the tool calls go to an MCP server. A tracing
  integration that listens to LangChain alone would miss both.
- **A trace holds what the person wrote.** It goes to a service outside the
  machine. That must be the choice of whoever runs the assistant, and it
  must be possible to trace without the texts.

## What Changes

- Record each turn as one trace: the message, the reply, the steps that ran,
  and under each step the model calls, the tool calls and the image request
  it made.
- Record for each model call its name, model, input, output, input and
  output tokens, cost and time, every attempt included.
- Record the run of the search agent as one unit, with its model calls and
  tool calls in order, so that its loop can be followed.
- Record each tool call with its name, arguments, outcome and time, and the
  image request with its model, cost and time.
- Take tokens and cost from the answer of the model service. No price list
  is kept in the code. A call whose cost the service does not report has an
  unknown cost, and the total says so.
- Group the traces of a session under its session id, and name the person
  when the conversation has a memory.
- Send the traces to LangFuse Cloud when its two keys are set in the
  environment. Without them nothing is sent and nothing else changes.
- Check the keys once, when a session starts. When they are refused or the
  service cannot be reached, the session runs without tracing and says why.
- Never let tracing change a conversation: a failure to record or to send is
  logged, and the reply is the one that would have been sent without it.
- Be able to trace without the content: with one setting, the texts and the
  person's name are left out, and the steps, tokens, cost and times stay.
- Never record an API key, and cut texts longer than 20,000 characters.
- Report for each turn what it used (model calls of every kind, tokens,
  cost, tool calls, image requests, seconds), with or without tracing, and
  the id of its trace.
- Add to the terminal command:
  - a line that says the session is being traced, with its session id,
  - `--no-tracing`, to send nothing even when the keys are set,
  - `--metrics`, to print after each reply what the turn used, and the
    totals of the session at the end.
- Send what is still pending before the command ends, waiting at most 10
  seconds.

Out of scope for this change:

- The evaluation suite, scores attached to traces, and datasets in the
  tracing service.
- Tracing inside the recipes MCP server (the time of the embedding and of
  the index). A tool call is measured from the side of the caller.
- Tracing the data pipeline. It calls no model.
- Prompts managed in the tracing service, sampling of traces, and alerts.
- Running LangFuse on this machine. It needs Docker, which this machine does
  not have. The hosted service is used.

## Capabilities

### New Capabilities
- `conversation-tracing`: the record of what the assistant did for each
  message. What a trace holds, where tokens and cost come from, how traces
  are grouped, when they are sent, what is never recorded, and what happens
  when the tracing service cannot be used.

### Modified Capabilities
- `conversation-orchestrator`: gains requirements for reporting what each
  turn used, reporting the trace of each turn, running without tracing, and
  what the terminal command says and prints about tracing and usage. No
  existing requirement changes.

`recipe-agent`, `recipes-mcp`, `recipe-search`, `recipe-catalog`,
`recipe-image` and `session-memory` do not change. What the search agent and
the image function do is the same; it is now recorded.

## Impact

- New code: one module that records a turn and sends it to the tracing
  service.
- Changed code: the function every model call goes through, the connection
  to the recipe tools, the image function, the search agent, the
  orchestrator (each step is recorded, the turn reports its usage and its
  trace), the settings and the terminal command.
- New dependency: `langfuse` (version 5.3 or later; it needs Python 3.11 or
  later and `langchain-core` 1 or later, both already met).
- New settings in `.env`: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`,
  `LANGFUSE_BASE_URL` (optional) and `TASTYAI_TRACE_CONTENT` (optional).
  The keys are written by the person who runs the assistant. They are never
  in the repository.
- An account is needed: a free LangFuse Cloud project. Its free plan allows
  50,000 units a month (a trace or an observation is one unit) and shows the
  data of the last 30 days. The estimate for the demo conversation is under
  100 units.
- Cost: tracing makes no model call. It adds no token to any call.
- What leaves the machine when tracing is on: the messages, the prompts, the
  replies, the arguments and results of the tools, the description of the
  image, the session id and the person's name. Today the same texts already
  go to the model service; the tracing service is a second receiver.
- Tests: the tests record into memory and send nothing. One live test sends
  one turn to the real service and reads it back.
- Later changes:
  - The evaluation suite can check a turn from its record (steps, calls,
    cost) and attach scores to its trace by id.
  - The demo video shows the session in the tracing service.
