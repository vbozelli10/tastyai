# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **What exists:** `tastyai.data.search` offers `RecipeSearch.search(query,
  filters, limit)` and `RecipeSearch.get(recipe_id)` over a Qdrant collection of
  30,000 recipes in local mode. Search alone takes a median of about 160 ms.
- **Startup is expensive:** loading the embedding model takes about 10 seconds
  and about 2 GB of memory.
- **One connection only:** Qdrant local mode locks its storage folder, so only
  one process can have the index open at a time.
- **The caller is an LLM agent,** not a person. It chooses a tool from its
  description, fills in the inputs from the input descriptions, and reads the
  result as fields. A vague description or an unclear error costs a wasted
  model call.
- **Machine:** a 16 GB Apple Silicon laptop with no Docker. Everything runs
  locally.

## Goals / Non-Goals

**Goals:**
- Offer search, get and compare as MCP tools that meet the `recipes-mcp` spec.
- Load the model and open the index once per server process.
- Keep the server a thin layer: no search logic of its own.
- Make every problem an agent can cause (bad input, unknown id) a clear
  message, never a crash.

**Non-Goals:**
- Network access, authentication or several users at once. One local
  application starts the server and is its only client.
- New search abilities (excluding an ingredient, filtering by cuisine). Those
  would change `recipe-search` in a later change.
- Deciding when to search or how to phrase a query. That belongs to the agents.
- MCP resources and prompts. Only tools are offered.

## Decisions

### D1. Library: FastMCP
Build the server with FastMCP. A tool is a typed Python function; the library
turns its signature and descriptions into the tool definition the agent sees,
and handles the protocol.
- **Alternatives rejected:** the low-level MCP SDK (the same result with much
  more code); plain Python functions given straight to the agent framework
  (simpler, but the brief asks for MCP, and the model and index would then live
  inside the agent process).

### D2. Transport: stdio, started by the application
The application that hosts the agents starts the server as a child process and
talks to it over standard input and output.
- **Why:** no port, no authentication, and the server stops when the
  application stops.
- **Consequence:** standard output belongs to the protocol. All logging goes to
  standard error, and nothing in the server prints.
- **Alternative rejected:** HTTP transport. It suits a server shared by several
  clients or run on another machine, which this exercise does not need. The
  tools would not change if it were added later.

### D3. Load once at startup, and fail early
The model and the index are loaded when the server starts, before it accepts
calls, and are kept for the life of the process.
- If the index folder is missing, the server exits with a non-zero code and a
  message naming `tastyai-data run all`.
- A warm-up query runs at startup so the first real search is not the slow one.
- **Alternative rejected:** loading on the first call. The first search would
  take 10 seconds and could hit the agent's timeout.

### D4. Tool names and inputs
Inputs are flat (no nested filter object) because models fill in flat inputs
more reliably.

| Tool | Inputs |
|---|---|
| `search_recipes` | `query` (required), `max_total_minutes`, `max_carbs_g`, `max_kcal`, `low_carb`, `vegetarian`, `dairy_free`, `limit` |
| `get_recipe` | `recipe_id` |
| `compare_recipes` | `recipe_ids` (2 to 5) |

- Every optional input defaults to "not set". Diet flags default to false,
  meaning "no restriction", not "must not be".
- Each description says what the input means, its unit and its allowed range,
  for example "Maximum total time in minutes, preparation included."
- The `search_recipes` description states that the query can be in any language
  and that cuisine belongs in the query text, since there is no cuisine filter.

### D5. Results are typed records
Each tool returns a typed record, which the library sends as structured content
with the same data as JSON text.

- **`search_recipes`** returns `recipes` (a list) and `count`. Each recipe has
  the fields listed in the spec. Ingredients and directions are left out to
  keep results small; the agent calls `get_recipe` for the one it picks.
- **`get_recipe`** returns the complete catalog record.
- **`compare_recipes`** returns `recipes` (title, total time, servings,
  nutrition per serving, diet flags for each id, in the order given) plus
  `fastest_id`, `fewest_carbs_id` and `fewest_kcal_id`.
- **Ties** go to the recipe given first. A recipe with unknown nutrition is left
  out of the two nutrition results; if no recipe has known nutrition, those two
  are empty.

### D6. Problems: empty results versus tool errors
Two different cases, handled differently.

- **Nothing matched** is a normal result: an empty `recipes` list with `count`
  0. It is not marked as an error, because the agent did nothing wrong and
  should try looser limits.
- **The agent must change its call** (unknown id, input out of range, empty
  query): the tool returns an MCP tool error with a message written for the
  agent, for example "Recipe rnlg-999 was not found" or "limit must be between
  1 and 25, got 500".
- Ranges are checked inside the tool, not only declared in the input schema,
  so the wording of the message is ours.
- `compare_recipes` checks every id before comparing. If any is unknown, the
  error names all the unknown ids and no partial comparison is returned.
- An unexpected exception is caught, logged to standard error and returned as a
  short tool error. The server keeps running.

### D7. A thin layer over `tastyai.data.search`
The tools translate inputs into `Filters`, call `RecipeSearch`, and shape the
result. Comparison is built from `RecipeSearch.get`; it adds no search logic.
- One `RecipeSearch` object is shared by all calls, and a lock makes calls run
  one at a time, since the local index is not built for parallel use. With one
  agent as the only client this costs nothing.

### D8. Limits live in settings
The result limit range (1 to 25), the compare range (2 to 5) and the search
time target (500 ms) are named constants in `settings.py`, next to the existing
search constants, and the tests read them from there.

### D9. Code layout and command
- Code in `src/tastyai/recipes_mcp/`: `server.py` (the tools), `models.py` (the
  result records), `__main__.py` (startup).
- A console command `tastyai-mcp` starts the server, with the same
  `--data-dir` option as `tastyai-data`.
- The package is not named `mcp`, to avoid confusion with the MCP library.

### D10. Testing
- **Tool tests** call the server object through FastMCP's in-memory client: no
  child process, fast, and they exercise the real tool definitions. They run
  against a small index built once per test session from the fixture recipes.
- **One end-to-end test** starts `tastyai-mcp` as a child process over stdio,
  lists the tools and runs a search, to prove the real startup path works.
- **Full-data tests** (the Spanish query and the 500 ms check) run against the
  real index and are skipped when it has not been built, like the existing
  `full_data` tests.
- **One startup test** points the server at an empty folder and checks the exit
  code and message.

## Risks / Trade-offs

- **Anything printed to standard output breaks the protocol** (a stray `print`,
  a library banner) → log to standard error only, and the end-to-end test over
  stdio would catch it.
- **The index is locked while the server runs,** so `tastyai-data run index`
  fails until the server is stopped → documented in the README; the error
  message from Qdrant is passed through.
- **Ten seconds to start** → the application starts the server once and keeps
  it for the whole session, never once per question.
- **Tool descriptions decide how well the agent uses the tools,** and that can
  only be judged with a real model → written carefully now, and measured by the
  evaluation suite in a later change.
- **Search results could grow the agent's context** → the limit is capped at 25
  and results leave out ingredients and directions (D5).
- **Recipe text comes from the internet** and is returned to a model as-is
  → the tools return it as data in named fields; how the agents treat it is
  part of the agents change.

## Open Questions

- Whether the search agent needs filters that don't exist yet (excluding an
  ingredient, a minimum protein). Decided when the agent is specified.
- Whether `compare_recipes` should also name the highest-protein recipe.