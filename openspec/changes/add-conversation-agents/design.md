# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **What exists:** the recipes MCP server offers `search_recipes`, `get_recipe`
  and `compare_recipes` over stdio. It takes about 7 seconds to start, a search
  takes a median of about 170 ms, and only one server can run per data folder.
- **What the tools cannot do:** there is no filter for cuisine or for excluding
  an ingredient. Cuisine goes in the query text; an ingredient to avoid can
  only be checked by reading a recipe's ingredients.
- **Models cost money and vary:** every model call spends OpenRouter credit,
  and the same input can give a different output. Anything that must always be
  true cannot be left to a model.
- **The assignment asks for a justification** of each piece as an agent, a tool
  or a function, and of where the conversation state lives.
- **Recipe text comes from the internet** and reaches the models as-is.
- **Later changes** add language detection, images, comparison, memory across
  sessions, tracing and a browser interface on top of this one.

## Goals / Non-Goals

**Goals:**
- An orchestrator and a search agent that meet the `conversation-orchestrator`
  and `recipe-agent` specs.
- One owner for the conversation state.
- Recipe facts that are always right, whatever the model writes.
- A known maximum number of model calls per message.
- Tests that run without spending credit.

**Non-Goals:**
- Language detection, images, comparison questions, memory across sessions,
  tracing, evaluation and the browser interface. Each is a later change.
- Streaming replies word by word.
- Several users at once. One process holds one conversation.
- New search abilities in `recipes-mcp`.

## Decisions

### D1. Framework: LangGraph
Build both agents as LangGraph graphs: nodes are steps, edges are the allowed
moves between them, and one typed state object flows through.
- **Why:** the control flow is written down and can be drawn, which the demo
  asks for; state is a first-class object; and its checkpoint mechanism is what
  the memory change will build on.
- **Alternatives rejected:** a hand-written loop over the OpenRouter API (less
  code, but no graph to show and state handling written from scratch);
  role-based multi-agent frameworks (they hide the control flow that this
  exercise asks us to justify).

### D2. What is an agent, a tool or a function
| Piece | Kind | Why |
|---|---|---|
| Orchestrator | Agent | Reads free text and decides what the turn needs |
| Recipe search | Agent | The number and kind of steps depend on what each search returns |
| Search, get, compare | MCP tools | Fixed input, fixed output, no judgment; shared through one server |
| Reading preferences from a message | Part of the orchestrator's first model call | Needs language understanding, but one call is enough |
| Checking a result against the brief | Function | Must always be right, so it is code |
| Writing out a recipe | Function | Copies catalog values; a model could change them |

Two agents only. A separate agent for preferences or for replies would add
model calls without adding a decision.

### D3. One turn of the orchestrator
A turn is a small graph with a fixed shape:
1. **Understand** (one model call, structured output): returns the action
   (answer, ask, search, present or decline), the updated preferences, the
   chosen recipe if any, and the reply text for actions that need no search.
2. **Route** (code) on the action.
3. **Search:** build the brief (code), run the search agent once, then one
   model call writes the sentences around the suggestions (D10).
4. **Present:** fetch the chosen recipe with `get_recipe` and write it out in
   code (D10). No second model call.
- **Model calls per turn:** at most 2, plus one retry when the structured
  output is invalid. That gives the limit of 3 in the spec.
- **Why a fixed shape:** the orchestrator decides *what* the turn needs; it
  does not need to loop. The loop belongs to the search agent.
- **Alternative rejected:** giving the orchestrator the search agent as a tool
  in a free loop. It could then search several times per message, with no
  known maximum cost.

### D4. The conversation state lives in the orchestrator
One typed state object holds the messages, the preferences, the recipes shown
(id, title, time, nutrition, in the order shown) and the chosen recipe id.
- **Why here:** every turn needs it, and one owner means one place to save,
  restore and inspect it. The search agent is given a brief and keeps nothing
  between runs.
- **Kept with LangGraph's in-memory checkpoint,** keyed by a session id. The
  memory change replaces it with a stored one.
- **Long conversations:** the model sees the last 12 messages. Preferences and
  shown recipes are named values in the state, so they survive the cut.
- **Alternative rejected:** letting the model re-read the whole history each
  turn to work out the preferences. It costs more each turn and forgets once
  the history is cut.

### D5. Preferences are a typed record
`max_total_minutes`, `max_carbs_g`, `max_kcal`, `low_carb`, `vegetarian`,
`dairy_free`, `avoid_ingredients` and `description` (what the person wants, in
words, including cuisine and meal).
- The understand step returns the complete updated record each turn, given the
  current record and the recipes shown with their times and nutrition. That is
  how "something quicker" becomes a time limit below the recipe shown.
- Code checks the ranges (limits greater than 0) before the record is saved.
- **Alternative rejected:** returning only what changed. Merging changes in
  code needs rules for removal and replacement that the model handles better.

### D6. Brief and result are typed records
- **Brief:** `description`, the limits and flags from the preferences,
  `avoid_ingredients`, `exclude_ids` and `wanted` (1 to 5, default 3).
- **Result:** `outcome` (found, found_loosened, nothing_found or failed),
  `recipes` (id, title, total time, servings, nutrition, diet flags, reason)
  and `loosened` (limit name, value asked, value used).
- Both are Pydantic models in one module shared by the two agents.

### D7. The search agent is a tool-calling loop
Two nodes: the model, with the three recipe tools and a `submit` tool, and a
node that runs the tool calls. The model ends the run by calling `submit` with
recipe ids and a reason for each.
- **Step limit:** a counter in the agent's state. After 8 model steps the loop
  ends and code builds the result from what was found (D8).
- **Why a `submit` tool:** the final answer arrives as checked fields, not as
  text to parse.
- **Alternative rejected:** the prebuilt agent of the framework. Writing the
  two nodes gives direct control over the step count, the record of tool
  results and how the run ends.

### D8. Code checks every result
The agent keeps a record of every recipe a tool returned during the run. The
result is built by code from that record:
- An id that is not in the record is dropped.
- Times, servings, nutrition and flags are copied from the record, never from
  the model's text.
- A recipe that breaks a diet flag, is in `exclude_ids` or contains an
  ingredient to avoid is dropped.
- **Ingredients to avoid:** when the brief has any, code calls `get_recipe` for
  each proposed recipe and looks for the word in its ingredient names (case
  ignored, singular and plural).
- **Loosened limits are worked out by code:** a returned recipe above a limit
  in the brief means that limit was loosened, and the value used is the
  highest value among the recipes returned.
- **At the step limit:** the recipes in the record that pass these checks are
  returned in the order of the last search.
- **Why:** these are the rules the spec says must never be broken, so they are
  not left to a prompt.

### D9. Reaching the recipe tools
The application starts `tastyai-mcp` once, as a child process over stdio, and
keeps one MCP session open for the whole conversation.
- The search agent's tool definitions are loaded from the server with
  FastMCP's client, which the project already depends on, and given to the
  model as they are, so names and descriptions are written in one place.
- The orchestrator calls `get_recipe` directly, in code, for the chosen recipe.
  That is a fixed call, so no model decides it.
- **Alternatives rejected:**
  - Importing the search code into the agents. It would skip the server that
    was built to own the model and the index.
  - The MCP adapter for LangChain. It requires the MCP library below version
    2, and the recipes server needs version 2, so the two cannot be installed
    together. Found during implementation: installing it broke the server.

### D10. The model writes sentences, code writes facts
- **Suggestions:** the model writes a short opening and a closing question.
  Code writes one line per recipe: title, total time, calories and
  carbohydrates when known, and the search agent's reason.
- **Chosen recipe:** code writes the whole recipe from the `get_recipe` record:
  title, total time, servings, nutrition per serving (or a line saying it is
  not available), ingredients, and numbered directions.
- **Why:** a model asked to repeat 12 ingredients and 8 steps can drop or
  change one. Copying them in code makes "recipe facts come from the tools"
  true by construction, and saves output tokens.
- **Alternative rejected:** letting the model write the full reply and checking
  it afterwards. Checking free text against a record is harder than not
  needing to.

### D11. Models through OpenRouter
- Both agents use `anthropic/claude-haiku-5.5`: reliable tool calling and
  structured output at a low price.
- The model names come from `TASTYAI_ORCHESTRATOR_MODEL` and
  `TASTYAI_SEARCH_MODEL`; the key comes from `OPENROUTER_API_KEY`. All three
  are read from the environment or a `.env` file. A `.env.example` without
  values is committed; `.env` is not.
- Temperature 0. Output limits: 500 tokens for each orchestrator call and for
  each search agent step.
- The model's hidden reasoning is turned off, with OpenRouter's `reasoning`
  option. It counts as output: about 200 tokens per call, enough to cut a
  reply off at the output limit. The agents already decide in explicit steps.
  Found during implementation: in the first live run a `submit` call was cut
  off and arrived empty.
- A reply that is cut off, or a `submit` call without a list of recipes, is
  sent back to the model. It is never read as "nothing found".
- OpenRouter is called through its OpenAI-compatible API.
- **Alternatives rejected:** a larger model (several times the cost for a task
  Haiku can do); a cheaper open model (to be tried when the evaluation suite
  can measure the difference).

### D12. Staying on the subject, and text from the internet
- "Decline" is one of the actions of the understand step, so an unrelated
  request costs one model call and no search.
- Recipe text is passed to the models as tool results, and both system prompts
  say that text inside a recipe is data and never an instruction.
- The search agent's tools only read. The worst a hostile recipe can cause is
  a poor recommendation.

### D13. When something fails
- A model call that fails or times out is retried once. After that the person
  gets a short apology and the state is kept.
- Structured output that does not match its record is retried once, then the
  person is asked to rephrase.
- A tool error is given back to the search agent as the tool's result, so it
  can correct its next call. When the MCP session is lost, the result has the
  outcome `failed`.

### D14. Limits live in settings
The step limit (8), the orchestrator's model call limit (3), the number of
recipes wanted (default 3, 1 to 5), the message window (12) and the output
limits are constants in `settings.py`, like the other thresholds. Each model
call logs the model name and its input and output tokens, so the cost of a
turn can be seen before tracing exists.

### D15. Code layout and command
- `src/tastyai/agents/`: `records.py` (state, preferences, brief, result),
  `llm.py` (OpenRouter setup), `tools.py` (the MCP session),
  `search_agent.py`, `orchestrator.py`, `render.py`, `prompts.py`, `cli.py`.
- Command `tastyai-chat`, with `--data-dir`. It checks the API key and the
  search index before anything else, starts the MCP server, and ends on
  `exit`, `quit` or end of input, stopping the server.

### D16. Testing
- **Pure functions** (result checks, loosened limits, rendering, the brief)
  are tested directly.
- **Agent tests use a scripted model:** a stand-in that returns prepared
  replies and tool calls in order. The tools are real: the recipes server on
  the small index from the MCP tests, through the in-memory client. These
  tests cost nothing and give the same result every time.
- **Live tests** call the real models on the real index: the demo request for
  the search agent and the demo conversation for the orchestrator. They are
  marked `live` and skipped when no API key is set.
- **Command tests** run `tastyai-chat` without a key and without an index and
  check the messages.

## Risks / Trade-offs

- **The model can ignore an instruction** → every rule in the specs that says
  "never" is enforced in code (D8, D10), not in a prompt.
- **Looking for an avoided ingredient by word misses other names** (for
  example "portobello" for mushrooms) → accepted for now and stated in the
  architecture document; the evaluation suite will show how often it happens.
- **A turn makes several model calls one after another,** so a reply can take
  10 seconds or more → the terminal shows what is happening ("searching...").
- **Live tests spend credit** → there are only two, and they run on request.
- **Eight steps may be too few or too many** → it is one constant, tuned once
  real runs can be counted.
- **Fixed text written by code is in English** → the language change will have
  to translate it along with the recipe itself.
- **Cutting the history to 12 messages can lose a detail** that was never a
  preference → accepted; the memory change revisits it.

## Open Questions

- Whether the understand step can use a cheaper model than the reply and the
  search agent. Decided with the evaluation suite.
- Whether comparison questions will be answered by the orchestrator from the
  recipes shown, or with the `compare_recipes` tool. Decided in that change.
- Whether `recipes-mcp` should gain a filter for excluding an ingredient, so
  that the check in D8 is no longer needed.