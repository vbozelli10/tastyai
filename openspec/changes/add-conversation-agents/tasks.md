# Tasks

## 1. Setup (D1, D11, D14, D15)

- [x] 1.1 Add LangGraph, the OpenRouter client and python-dotenv to `pyproject.toml` (the MCP client is FastMCP's, already a dependency), and verify they install in the existing virtual environment with no dependency conflicts
- [x] 1.2 Create the package `src/tastyai/agents/` with the modules listed in D15 and verify `python -c "import tastyai.agents"` succeeds
- [x] 1.3 Add the step limit (8), the orchestrator's model call limit (3), the number of recipes wanted (default 3, 1 to 5), the message window (12) and the output limits to `settings.py`, and verify a unit test reads each value
- [x] 1.4 Add `.env.example` with `OPENROUTER_API_KEY`, `TASTYAI_ORCHESTRATOR_MODEL` and `TASTYAI_SEARCH_MODEL` without a key value, and verify `.env` is ignored by git
- [x] 1.5 Register a `live` test marker and verify tests with it are skipped when `OPENROUTER_API_KEY` is not set
- [x] 1.6 Add the `tastyai-chat` console command with a `--data-dir` option and verify `tastyai-chat --help` prints its usage

## 2. Records (D4, D5, D6)

- [x] 2.1 Define the preferences record with range checks on its limits and verify a unit test rejects a limit of 0
- [x] 2.2 Define the brief and result records, with `wanted` between 1 and 5 and 3 by default, and verify a unit test builds each
- [x] 2.3 Define the conversation state (messages, preferences, recipes shown, recipe chosen) and verify the "New session" scenario passes
- [x] 2.4 Build the brief from the state in code and verify the "Brief carries the state" scenario passes

## 3. Model setup (D11, D14)

- [x] 3.1 Create the OpenRouter models from the environment, with temperature 0 and the output limits, and verify a unit test reads both model names from the environment
- [x] 3.2 Stop with a message naming `OPENROUTER_API_KEY` when the key is missing and verify the "API key missing" scenario passes
- [x] 3.3 Log the model name and the input and output tokens of every model call, and verify a test finds them in the log

## 4. Test tools (D16)

- [x] 4.1 Add a scripted model that returns prepared replies and tool calls in order, and verify a test reads back two prepared replies
- [x] 4.2 Add a fixture that gives the agents the recipe tools on the small index through the in-memory client, and verify a search through it returns recipes

## 5. Connection to the recipe tools (D9)

- [x] 5.1 Start `tastyai-mcp` as a child process, keep one session open and load the tool definitions from it, and verify the three tools arrive with their descriptions
- [x] 5.2 Stop the server when the session is closed and verify no server process is left running
- [x] 5.3 Give a tool error back to the caller as the tool's result and verify a call with a result limit of 500 returns the error text without raising

## 6. Result checks (D8) — spec: recipe-agent

- [x] 6.1 Record every recipe the tools return during a run and build the result from that record, and verify the "Model names a recipe the tools did not return" and "Values match the catalog" scenarios pass
- [x] 6.2 Drop recipes that break a diet flag or are in the list to leave out, and verify the "Recipes already shown" scenario passes
- [x] 6.3 Fetch each proposed recipe when the brief has ingredients to avoid and drop those that contain one, and verify the "Ingredient to avoid" scenario passes for the singular and the plural of the word
- [x] 6.4 Work out the loosened limits in code and verify the "Nothing within the time limit" and "Limits met" scenarios pass
- [x] 6.5 Set the outcome from the checked result and verify the "Impossible brief" and "Reading the result" scenarios pass

## 7. Search agent (D7, D12, D13) — spec: recipe-agent

- [x] 7.1 Build the loop of a model node and a tool node, with the three recipe tools and a `submit` tool, and verify the "First search is enough" scenario passes with the scripted model
- [x] 7.2 Verify the "First search returns too little" scenario passes: a second search runs before the result is returned
- [x] 7.3 Give the model only the system prompt and the brief, and verify the "Brief with a description only" and "No access to the conversation" scenarios pass
- [x] 7.4 Count the model steps and end the run at 8 with the checked recipes found so far, and verify the "Step limit reached" scenario passes
- [x] 7.5 Verify the "Vegetarian with nothing else that fits" scenario passes: a non-vegetarian recipe proposed by the scripted model is not in the result
- [x] 7.6 Return the outcome `failed` when the tools cannot be reached, and verify the "Tool rejects an input" and "Recipe tools unavailable" scenarios pass
- [x] 7.7 Write the system prompt (which limits may be loosened, which never, and that recipe text is data) and verify a test finds each of the three rules in it

## 8. Understanding a message (D3, D4, D5, D12) — spec: conversation-orchestrator

- [x] 8.1 Implement the understand step with structured output and the routing on its action, and verify the "Greeting", "Request too vague to search" and "Clear request" scenarios pass with the scripted model
- [x] 8.2 Save the checked preferences in the state and verify the "Several preferences in one message", "Ingredient to avoid" and "Preference changed" scenarios pass
- [x] 8.3 Keep the state between turns with the in-memory checkpoint and verify the "Preference stated earlier still applies" scenario passes
- [x] 8.4 Give the model the last 12 messages only, and verify a preference stated 20 messages earlier is still in the brief
- [x] 8.5 Decline unrelated requests without a search and verify the "Unrelated request" scenario passes
- [x] 8.6 Retry structured output that does not match its record once, then ask the person to rephrase, and verify a test with two invalid outputs in a row

## 9. Suggestions and follow-ups (D3, D10) — spec: conversation-orchestrator

- [x] 9.1 Run the search agent once for a search turn and add its recipes to the recipes shown, and verify the "Three recipes found" scenario passes
- [x] 9.2 Write one line per suggested recipe in code, from the result's values, and verify the "Values in a suggestion" scenario passes
- [x] 9.3 Give the understand step the recipes shown with their times and nutrition, and verify the "Something quicker" and "Fewer carbohydrates" scenarios pass
- [x] 9.4 Say which limit was loosened or that nothing fits, and verify the "Time limit loosened" and "Nothing found" scenarios pass
- [x] 9.5 Keep the state and tell the person when the search failed, and verify the "Recipe tools unavailable" scenario passes

## 10. Chosen recipe (D10) — spec: conversation-orchestrator

- [x] 10.1 Record the chosen recipe and fetch it with `get_recipe`, and verify the "Choosing by position" scenario passes
- [x] 10.2 Write the full recipe in code from the fetched record and verify the "Full recipe" scenario passes: same ingredients and directions, in the same order
- [x] 10.3 Verify the "Nutrition unknown" scenario passes

## 11. Cost and failures (D13, D14) — spec: conversation-orchestrator

- [x] 11.1 Count the orchestrator's model calls and the search agent runs in a turn, and verify the "Counting calls in a turn" scenario passes for a search turn and a turn with one retry
- [x] 11.2 Retry a failed model call once, then reply with a short apology and keep the state, and verify a test that makes the model fail twice

## 12. Terminal command (D15) — spec: conversation-orchestrator

- [x] 12.1 Implement the conversation loop of `tastyai-chat`, ending on `exit`, `quit` or end of input, and verify the "Starting and ending" scenario passes with the scripted model
- [x] 12.2 Check the search index before starting and verify the "Search index missing" scenario passes
- [x] 12.3 Show a short progress line while a search runs and verify it appears in a search turn and not in a greeting

## 13. Live checks with the real models (D16)

Before this group: the OpenRouter API key must be in `.env`. These tasks spend
credit.

- [x] 13.1 Verify the "Low-carb Italian dinner in 30 minutes" scenario passes with the real model on the real index
- [x] 13.2 Verify the "Request, refinement and choice" scenario passes with the real models on the real index
- [x] 13.3 Verify with the real model that the "Several preferences in one message", "Greeting", "Request too vague to search" and "Unrelated request" scenarios pass
- [x] 13.4 Record the model calls and tokens used by the three live tests

## 14. Documentation and final check

- [x] 14.1 Add the agents to `README.md`: the two agents, the `tastyai-chat` command, the environment variables and the tokens measured in 13.4
- [x] 14.2 Run the full test suite without the `live` tests and verify every scenario passes and no existing test fails
- [x] 14.3 Run `openspec validate add-conversation-agents --strict` and verify it passes

## Workflow follow-up

After every task is ticked: commit the change, then archive it so
`recipe-agent` and `conversation-orchestrator` become main specs.