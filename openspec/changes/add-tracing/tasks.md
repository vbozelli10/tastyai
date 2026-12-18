# Tasks

## 1. Setup (D15, D16) — spec: conversation-tracing

- [x] 1.1 Add `langfuse>=5.3` to the dependencies in `pyproject.toml`, install it, and verify `python -c "import langfuse"` succeeds, `pip check` reports no conflict and the existing tests of the agents still pass
- [x] 1.2 Add the tracing constants to `settings.py` (the names of the three LangFuse variables and of `TASTYAI_TRACE_CONTENT`, 5 seconds to check the keys, 10 seconds to send at the end, 20,000 characters for a text, the tag `tastyai`) and verify a unit test reads each value
- [x] 1.3 Add the four variables to `.env.example` with empty values and a comment each, and verify a unit test finds the four names and no value
- [x] 1.4 Create `src/tastyai/agents/tracing.py` with the records of D4 and D7 (a record of a turn, the usage, the trace report) and verify `python -c "import tastyai.agents.tracing"` succeeds without importing `langfuse`, and an empty usage holds zeros and a complete cost

## 2. The record of a turn (D4, D5, D6, D9) — spec: conversation-tracing

- [x] 2.1 Open and close records as a tree, each with its kind, name, start, seconds and status, and verify a unit test of three nested records and of one that fails
- [x] 2.2 Find the record of the running turn through a context variable, and verify unit tests: a record opened inside an asyncio task is placed under the one open when the task was created, two tasks side by side both record under their parent, and a call made with no record open records nothing and raises nothing
- [x] 2.3 Work out the usage of a turn from its tree, and verify the "Totals of a search turn" and "The cost of a turn with an image" scenarios pass as unit tests
- [x] 2.4 Mark a total as incomplete when a call has no cost, and verify the "No cost reported" and "A call with no answer" scenarios pass
- [x] 2.5 Cut a text at 20,000 characters with a mark, and verify the "A long text" and "A short text" scenarios pass
- [x] 2.6 Leave the content out in the recorder when content is switched off, and verify a unit test in which a sink that keeps everything it is given holds no input, no output and no name
- [x] 2.7 Guard every call into the recorder and the sink, and verify a unit test in which a sink that raises on every call lets the work inside the record run to its end, logs one line and marks the trace as failed

## 3. Model calls (D5, D6) — spec: conversation-tracing

- [x] 3.1 Record each attempt of `call_model` with its label, the model, the messages, the answer and the tokens, and verify the "One call" scenario passes with the scripted model
- [x] 3.2 Read the cost from the usage of the answer and verify the "A reported cost" scenario passes with a scripted answer that reports a cost
- [x] 3.3 Record a failed attempt with its error and verify the "A call that is tried again" scenario passes
- [x] 3.4 Verify the "Output that was not valid" scenario passes: two model calls recorded for one structured output
- [x] 3.5 Verify the log line of a model call is the same as before this change and every existing test of `llm.py` passes

## 4. Tool calls, the image and the search agent (D3, D5, D13) — spec: conversation-tracing

- [x] 4.1 Record each call of a recipe tool in `RecipeTools.call` with its arguments, result, outcome and time, and verify the "A search that succeeds", "A tool error" and "The connection is lost" scenarios pass
- [x] 4.2 Record the image in the image function with its model, description, requests, cost and status, and verify the "An image is generated", "A stored image is reused" and "No image could be generated" scenarios pass with the stand-in for the image service
- [x] 4.3 Record a run of the search agent with its brief and result, and verify the "Two searches and a submit" scenario passes: the order of the records under the run is model, tool, model, tool, model, then the checks
- [x] 4.4 Verify the "A run that fails" and "The step limit" scenarios pass
- [x] 4.5 Verify every existing test of the search agent, the tools and the image passes unchanged

## 5. The steps of a turn (D1, D3, D5) — spec: conversation-tracing

- [x] 5.1 Give the conversation something optional to trace with, and verify every existing test passes with none given ("A conversation that is given no tracing" scenario of the orchestrator spec)
- [x] 5.2 Open the record of the turn in `send` with the message as input and close it with the reply, and verify the "One message", "Four messages" and "A turn that fails" scenarios pass
- [x] 5.3 Wrap each node of the turn's graph to record its step, and verify the "A direct answer", "A search", "A chosen recipe" and "A comparison" scenarios pass
- [x] 5.4 Verify a test that compares the nodes of the turn's graph with the names that are wrapped, so that a node added later cannot be left out
- [x] 5.5 Record what each step decided (D5) and verify the "A call made by the orchestrator", "A translation" and "Images switched off" scenarios pass
- [x] 5.6 Record the memory status on the step remember and verify the "A turn that saved to memory" scenario passes
- [x] 5.7 Put the totals, the action and the language on the record of the turn and verify the "The action and the language" scenario passes
- [x] 5.8 Record the start of a session as its own trace when it read the memory or called a model, and verify the "The start of a session of a returning person" and "The start of a session without memory" scenarios pass

## 6. What a turn reports (D7) — spec: conversation-orchestrator

- [x] 6.1 Add the usage to the turn result and verify the "A direct answer and its usage", "A search turn and its usage" and "A turn in Spanish and its usage" scenarios pass
- [x] 6.2 Verify the "A turn with an image and its usage" and "A cost that is not known" scenarios pass
- [x] 6.3 Verify the "Usage with tracing off" scenario passes, and that `model_calls`, `translation_calls` and `search_runs` of a turn hold what they held before this change
- [x] 6.4 Add the trace report to the turn result and verify the "A traced turn", "Two traced turns", "A turn with tracing off" and "A turn whose recording failed" scenarios pass
- [x] 6.5 Add the usage to the welcome and verify a welcome in Spanish reports one model call and a welcome in English none

## 7. Session, person, content and secrets (D8, D9) — spec: conversation-tracing

- [x] 7.1 Give each trace the session id and the tag, and verify the "Traces of one session" and "Two sessions" scenarios pass
- [x] 7.2 Give each trace the name of the person when the conversation has a memory, and verify the "A named person" and "A conversation without a memory" scenarios pass
- [x] 7.3 Read `TASTYAI_TRACE_CONTENT` and verify the "Content switched off", "The numbers stay" and "No name with content switched off" scenarios pass on a scripted search turn
- [x] 7.4 Verify the "The key of the model service" and "The keys of the tracing service" scenarios pass by searching every field of a recorded turn with a search, a translation and an image
- [x] 7.5 Verify the "The same conversation with and without tracing" scenario passes
- [x] 7.6 Verify the "A scripted conversation" and "No keys are needed" scenarios pass with no key in the environment and the network closed to the test

## 8. Sending to the tracing service (D10, D11, D12, D17) — spec: conversation-tracing

- [x] 8.1 Add to the tests a stand-in for the tracing service (a small HTTP server on this machine that can accept, refuse the keys, answer slowly or be closed) and verify it counts the requests it gets
- [x] 8.2 Add the LangFuse sink, which opens and closes an observation of the type of D3 for each record, with the usage and cost of a call, and verify a scripted turn sent to the stand-in arrives after the sending at the end
- [x] 8.3 Decide whether tracing is on from the environment and verify the "Both keys set", "No key set", "One key missing" and "Switched off with the keys set" scenarios pass
- [x] 8.4 Check the keys once when a session starts, for at most 5 seconds, and verify the "Keys that are refused", "The service cannot be reached" and "Keys that are accepted" scenarios pass against the stand-in
- [x] 8.5 Verify the "The service goes away during a session" and "A slow tracing service" scenarios pass against the stand-in
- [x] 8.6 Send what is waiting when the conversation ends, for at most 10 seconds, and verify the "The conversation ends" and "The service cannot be reached at the end" scenarios pass
- [x] 8.7 Verify the "Recording fails inside a step" scenario passes with a sink that raises in the middle of a search turn

## 9. The terminal command (D14) — spec: conversation-orchestrator

- [x] 9.1 Trace in the command only when it makes its own models or is given something to trace with, and verify every existing test of the command passes with real-looking keys of the tracing service in the environment and no request made
- [x] 9.2 Check the keys while the recipe tools start and print the line of D14, and verify the "Keys set", "No keys", "Keys that the service refuses" and "Only one key" scenarios pass against the stand-in
- [x] 9.3 Add `--no-tracing` and verify the "Run without tracing" scenario passes
- [x] 9.4 Send what is waiting when the command ends, also after an interruption from the keyboard, and verify the "Ending a traced session" and "The program is interrupted" scenarios pass
- [x] 9.5 Add `--metrics` and verify the "Usage after a reply", "Totals of the session", "An incomplete cost" and "Without the option" scenarios pass
- [x] 9.6 Verify the "Tracing switched off" scenario of "Runs without tracing when asked" passes

## 10. Live checks (D17, Open Questions) — spec: conversation-tracing

- [x] 10.1 Ask the person to create a LangFuse Cloud project and write its two keys into `.env` themselves, and verify the check of the keys succeeds with them, without printing a key
- [x] 10.2 Add a live test that sends one turn and reads its trace back by id, skipped when the keys of the tracing service are not set, and verify the "One turn read back" scenario passes with `pytest --live -m live`
- [x] 10.3 Record in the design whether the answer of the model service holds the cost and whether the tracing service shows it, and ask for the cost in the request if the answer holds none
- [x] 10.4 Hold the demo conversation in Spanish in the terminal with tracing on and `--metrics`, verify the "The demo conversation as a session" scenario passes, and record in the design the lines printed, the units used and the totals of the session
- [x] 10.5 Open the trace of the search turn in the tracing service, verify the "The graph of a search turn" scenario passes, and record in the design what the graph shows; if no graph is shown, stop and ask the person how to go on
- [x] 10.6 Measure the time tracing adds to a turn with the scripted model and the real service, and record it in the design
- [x] 10.7 Hold one turn with `TASTYAI_TRACE_CONTENT=off` and verify by reading the trace back that it holds no message and no reply
- [x] 10.8 Run all live tests, verify they pass, and verify every turn of the tests that are given nothing to trace with reports that tracing is off

## 11. Documentation and final checks

- [x] 11.1 Add a "Tracing" section to the README (what a trace holds and its shape, why it is recorded by hand, where tokens and cost come from, how to switch it on, what leaves the machine and how to leave the content out, the measured numbers) and verify it names the limitations listed under Risks in the design
- [x] 11.2 Add the rules this change enforces to the table "What the model decides and what code guarantees" in the README, and the two options and the four variables to the part about starting a conversation
- [x] 11.3 Run the full suite without live tests and verify it passes, the tests that existed before this change included
- [x] 11.4 Update the status table, the test counts and the project layout in the README and verify they match the repository
- [x] 11.5 Run `openspec validate add-tracing --strict` and verify it passes
