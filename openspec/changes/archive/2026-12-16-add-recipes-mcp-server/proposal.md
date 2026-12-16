# Proposal

## Why

The recipe catalog can be searched today, but only from Python code inside this
project. The agents that come next need to search it as a tool: something they
can call by name, with clear inputs and outputs, without knowing how search
works underneath.

Search also has two costs that should be paid once, not by every agent: loading
the embedding model takes several seconds and about 2 GB of memory, and the
local vector database allows only one open connection at a time. A single
server that owns both and offers search as tools solves this, and the Model
Context Protocol (MCP) is the standard way to offer tools to agents.

Putting search behind MCP also keeps the agents independent of it. The search
method, the model or the database can change later without touching agent
code, and the tools can be tested on their own.

## What Changes

- Add a recipes MCP server that loads the embedding model and opens the search
  index once, at startup.
- Offer three tools:
  - **Search recipes:** a text query in any language, optional limits on time,
    carbohydrates and calories, optional diet flags, and a result limit.
  - **Get a recipe:** the complete record for one recipe id, including
    ingredients, directions and the source link.
  - **Compare recipes:** two or more recipe ids side by side on time, servings,
    nutrition per serving and diet flags, with the differences worked out.
- Describe each tool and each input in plain language, so an agent can choose
  the right tool and fill in its inputs from the description alone.
- Return structured results, not free text, so agents read fields instead of
  parsing sentences.
- Report problems as clear results an agent can act on: an unknown recipe id,
  no recipes matching, or an input outside its allowed range. The server does
  not crash on bad input.
- Add a command that starts the server, and fail at startup with a clear
  message when the search index has not been built.

Out of scope for this change: the agents themselves and how they decide which
tool to call, language detection, memory, image generation, tracing, the chat
interface, and running the server over a network with authentication. The
server runs locally, started by the application that uses it.

## Capabilities

### New Capabilities
- `recipes-mcp`: the recipe tools offered to agents (search, get, compare),
  their inputs, their results and how they report problems.

### Modified Capabilities
None. `recipe-search` is used as it is; its requirements do not change.

## Impact

- New code: the MCP server, its three tools and their tests.
- New dependency: an MCP server library.
- Existing code: none changed. The server calls the search module added by
  `add-recipe-data-pipeline`.
- Requires: the search index built by `tastyai-data run all`.
- Resources: one long-running local process holding the embedding model
  (about 2 GB of memory, several seconds to start).
- Cost: no OpenRouter spending. The tools use no LLM.
- Later changes (the search agent and the orchestrator) will depend on
  `recipes-mcp`.