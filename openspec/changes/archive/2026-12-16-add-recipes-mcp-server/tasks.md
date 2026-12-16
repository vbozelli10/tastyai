# Tasks

## 1. Setup (D1, D8, D9)

- [x] 1.1 Add FastMCP to the dependencies in `pyproject.toml` and verify it installs in the existing virtual environment
- [x] 1.2 Create the package `src/tastyai/recipes_mcp/` with `server.py`, `models.py` and `__main__.py`, and verify `python -c "import tastyai.recipes_mcp"` succeeds
- [x] 1.3 Add the result limit range (1 to 25), the compare range (2 to 5) and the search time target (500 ms) to `settings.py`, and verify a unit test reads each value
- [x] 1.4 Add the `tastyai-mcp` console command with a `--data-dir` option and verify `tastyai-mcp --help` prints its usage

## 2. Test index

- [x] 2.1 Add a session fixture that builds a small search index from the fixture recipes in a temporary folder, and verify a search against it returns recipes
- [x] 2.2 Add a fixture that connects FastMCP's in-memory client to the server using that index, and verify the client can list the server's tools

## 3. Startup (D2, D3) — spec: recipes-mcp

- [x] 3.1 Load the embedding model and open the index once at startup, run a warm-up query, and verify with a test that two tool calls use the same search object
- [x] 3.2 Exit with a non-zero code and a message naming `tastyai-data run all` when the index folder is missing, and verify the "Index missing" scenario passes
- [x] 3.3 Send all logging to standard error and verify nothing but protocol messages is written to standard output during startup and a tool call

## 4. Result records (D5)

- [x] 4.1 Define the typed records for a search result, a full recipe and a comparison, and verify a unit test builds each from a catalog row
- [x] 4.2 Verify the search result record has every field named in "Search results are structured" and leaves out ingredients and directions

## 5. Search tool (D4, D5, D7) — spec: recipes-mcp

- [x] 5.1 Implement `search_recipes` with flat inputs that translate into `Filters`, and verify the "Query with a time limit and a diet flag" scenario passes
- [x] 5.2 Return `recipes` and `count` as structured content and verify the "Reading a field" scenario passes
- [x] 5.3 Verify the "Default number of results" scenario passes
- [x] 5.4 Verify the "Impossible limits" scenario passes: an empty list, `count` 0, not marked as an error

## 6. Get tool (D5, D6) — spec: recipes-mcp

- [x] 6.1 Implement `get_recipe` and verify the "Known id" scenario passes
- [x] 6.2 Return a tool error naming the id for an unknown recipe and verify the "Unknown id" scenario passes

## 7. Compare tool (D5, D6) — spec: recipes-mcp

- [x] 7.1 Implement `compare_recipes` returning each recipe in the order given plus `fastest_id`, `fewest_carbs_id` and `fewest_kcal_id`, and verify the "Two recipes" scenario passes
- [x] 7.2 Leave recipes with unknown nutrition out of the two nutrition results and verify the "A recipe with unknown nutrition" scenario passes
- [x] 7.3 Give ties to the recipe listed first and verify a unit test with two equal total times
- [x] 7.4 Check every id before comparing, name all unknown ids in the error, and verify the "One id is not in the catalog" scenario passes

## 8. Input checks and errors (D6) — spec: recipes-mcp

- [x] 8.1 Check the result limit, the three numeric limits and the query inside the tool, and verify the "Result limit too high" and "Empty query" scenarios pass
- [x] 8.2 Check the number of ids given to `compare_recipes` and verify the "Only one recipe to compare" scenario passes
- [x] 8.3 Catch unexpected exceptions, log them to standard error and return a short tool error, and verify a test that forces a failure inside a tool
- [x] 8.4 Verify the "The server survives a bad call" scenario passes
- [x] 8.5 Add a lock so calls run one at a time and verify two searches sent together both return correct results

## 9. Tool descriptions (D4) — spec: recipes-mcp

- [x] 9.1 Write the description of each tool and each input, with the unit and allowed range of every limit, and verify the "Listing the tools" scenario passes
- [x] 9.2 Verify the `search_recipes` description says the query can be in any language and that cuisine belongs in the query text

## 10. Real server and full data (D2, D10)

- [x] 10.1 Add a test that starts `tastyai-mcp` as a child process over stdio, lists the tools and runs one search, and verify it passes against the real index
- [x] 10.2 Verify the "Query in Spanish" scenario passes against the real index
- [x] 10.3 Measure 20 different searches through the tool after startup and verify the "Twenty searches" scenario passes (median under 500 ms)

## 11. Documentation and final check

- [x] 11.1 Add the MCP server to `README.md`: how to start it, the three tools, and that the index cannot be rebuilt while it runs
- [x] 11.2 Run the full test suite and verify every `recipes-mcp` scenario passes and no existing test fails
- [x] 11.3 Run `openspec validate add-recipes-mcp-server --strict` and verify it passes

## Workflow follow-up

After every task is ticked: commit the change, then archive it so `recipes-mcp`
becomes a main spec.