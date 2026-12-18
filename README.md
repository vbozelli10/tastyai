# TastyAI — Architecture

TastyAI is an agentic meal-recommendation assistant, built as the final exercise of
"The Path to become an AI Engineer". A person asks for a meal in English, Spanish or
Portuguese ("a low-carb Italian dinner"). The assistant finds recipes in a catalog of
30,000, refines them ("something quicker"), compares them ("which has fewer
calories?"), presents the one chosen in full with a picture of the dish, and remembers
the person's diet in the next session.

This document describes how it is built: the components, how one message flows through
them, what is left to a model and what code guarantees, how each turn is traced, and how
the whole is evaluated. It was developed spec-first with
[OpenSpec](https://github.com/Fission-AI/OpenSpec); the twelve changes and their design
decisions are in `openspec/changes/archive/` (see [How it was specified](#16-how-it-was-specified)).

**Contents**

1. [The assignment, and where each part is](#1-the-assignment-and-where-each-part-is)
2. [System overview](#2-system-overview)
3. [The recipe data pipeline](#3-the-recipe-data-pipeline)
4. [Search over the vector database](#4-search-over-the-vector-database)
5. [The recipes MCP server](#5-the-recipes-mcp-server)
6. [The agents](#6-the-agents)
7. [What the model decides and what code guarantees](#7-what-the-model-decides-and-what-code-guarantees)
8. [Observability: tracing](#8-observability-tracing)
9. [The evaluation suite](#9-the-evaluation-suite)
10. [Models, limits and cost](#10-models-limits-and-cost)
11. [State and storage](#11-state-and-storage)
12. [When something fails](#12-when-something-fails)
13. [Tests and continuous integration](#13-tests-and-continuous-integration)
14. [Setup and running](#14-setup-and-running)
15. [Project layout](#15-project-layout)
16. [How it was specified](#16-how-it-was-specified)
17. [Known limitations](#17-known-limitations)

## 1. The assignment, and where each part is

| Requirement | How it is met | Section |
|---|---|---|
| An orchestrator and specialized agents, at least one truly agentic | A LangGraph orchestrator with a fixed graph per turn, and a search agent that runs in a loop, choosing its own tool calls until it has enough recipes | [6](#6-the-agents) |
| MCP | The search, lookup and comparison tools are served by a FastMCP server over stdio; the agents reach the catalog only through it | [5](#5-the-recipes-mcp-server) |
| A vector database from RecipeNLG, with structured output | 30,000 enriched recipes embedded with `bge-m3` in Qdrant; every tool and every agent result is a typed record | [3](#3-the-recipe-data-pipeline), [4](#4-search-over-the-vector-database) |
| Language detection | The orchestrator returns the language of each message; replies written by code are translated and checked | [6.5](#65-language) |
| An AI image of the chosen recipe | A function, not an agent, makes one picture per chosen recipe and stores it | [6.6](#66-recipe-image) |
| Recipe comparison | Questions about recipes already shown are answered from the `compare_recipes` tool, with numbers worked out by code | [6.4](#64-comparison-questions) |
| Memory across sessions | Typed values (diet, ingredients to avoid, language, recipes chosen) in a SQLite file per machine, read before a session and saved after each turn | [6.7](#67-memory-across-sessions) |
| OpenRouter within a budget | Every model and the image API go through OpenRouter; each turn has a hard limit of calls; a turn costs about $0.002, a picture $0.008 | [10](#10-models-limits-and-cost) |
| Each interaction inspectable as a trace | Each turn is one LangFuse trace: its steps, model calls with tokens and cost, tool calls, the image | [8](#8-observability-tracing) |
| An evaluation suite, deterministic code and LLM-as-a-judge, for regression in CI | 20 fixed conversations checked by 7 rules and 9 expected behaviours in code, and judged by a second model on 4 criteria; a saved baseline; GitHub Actions | [9](#9-the-evaluation-suite) |
| Spec-driven development | 12 OpenSpec changes, 9 capabilities, every task ticked against a passing check | [16](#16-how-it-was-specified) |

## 2. System overview

```mermaid
flowchart LR
    subgraph offline["Offline, once"]
        csv[("RecipeNLG CSV<br>2.2 M recipes")] --> pipe["Data pipeline<br>8 stages, no LLM"]
        usda[("USDA<br>FoodData Central")] --> pipe
        pipe --> cat[("Catalog<br>30,000 recipes<br>Parquet")]
        cat --> idx[("Qdrant index<br>bge-m3 embeddings")]
    end

    person(["Person<br>terminal"]) <--> chat["tastyai-chat"]

    subgraph assistant["Assistant process"]
        chat --> orch["Orchestrator<br>LangGraph, fixed graph"]
        orch -- brief --> sa["Search agent<br>LangGraph loop"]
        sa -- result --> orch
        orch --> img["Image function"]
        orch <--> mem[("Memory<br>SQLite")]
        tr["Tracer"] -.records.- orch
    end

    sa -- "MCP: search / get / compare" --> mcp["Recipes MCP server<br>FastMCP, stdio"]
    orch -- "MCP: get / compare" --> mcp
    mcp --> idx

    orch -- model calls --> or{{"OpenRouter"}}
    sa -- model calls --> or
    img -- image API --> or
    tr -.traces and scores.-> lf{{"LangFuse Cloud"}}

    evals["tastyai-eval<br>20 cases, checks, judge"] --> orch
    evals -- judge calls --> or
    evals -.scores.-> lf
```

| Component | Kind | Built with | Its job |
|---|---|---|---|
| Data pipeline | Batch code | Polars, NLTK, USDA tables, `bge-m3` | Turn the raw dataset into a catalog where every recipe has time, servings, nutrition, diet flags, cuisine and meal type |
| Search | Library | Qdrant (local mode), `sentence-transformers` | Rank recipes by meaning, with hard filters on time, nutrition and diet |
| Recipes MCP server | Tool server | FastMCP over stdio | Offer search, lookup and comparison to the agents as typed tools |
| Orchestrator | Workflow agent | LangGraph, OpenRouter | Understand each message, keep the conversation state, decide what the turn does, write the reply |
| Search agent | Autonomous agent | LangGraph, OpenRouter, MCP | Find the recipes that fit a brief, choosing its own searches in a loop |
| Translation | One model call plus a code check | OpenRouter | Put replies written by code into the person's language without changing a fact |
| Image function | Function | OpenRouter image API | One picture of the chosen dish, described by code from the catalog record |
| Memory | Store | SQLite | What a person stated, kept between sessions |
| Tracer | Instrumentation | LangFuse SDK | Record each turn as a tree, report what it used, send it to LangFuse |
| Evaluation | Command and CI | Pydantic, YAML, GitHub Actions | Hold fixed conversations, check and judge them, compare with a baseline |

**The design in one paragraph.** Models do what only a model can do: understand a
message, choose searches, write a friendly sentence, translate, draw. Everything that
must be true is done or checked by code: which recipes exist, their numbers, the diet,
the full recipe, the cost of a turn, what is remembered. A model's output is always a
typed record checked before it is used. The numbers about recipes are written by code;
a translation's numbers are checked against the English, and code removes any number
from the sentences of a comparison. This is what lets a cheap model ($0.10 per million input tokens) hold the
conversation, and what the evaluation's rules check on every run.

## 3. The recipe data pipeline

The source is [RecipeNLG](https://huggingface.co/datasets/Mahimas/recipenlg): 2,231,142
recipes in a 2.3 GB CSV with a title, ingredients, directions, a link and ingredient
names, and nothing else. It has no cooking time, servings, nutrition, cuisine or diet,
and it is not clean. **No LLM is used in the pipeline:** every added field comes from
rules, a public nutrition database or a local embedding model, so the catalog is free to
build and identical on every run.

| # | Stage | What it does | Recipes after | Time |
|---|---|---|---:|---:|
| 1 | `read` | Streams the CSV, assigns stable ids (`rnlg-<row>`) | 2,231,142 | 4 s |
| 2 | `clean` | Drops incomplete recipes; fixes titles, store ads, brand words, split lines | 2,173,785 | 5 s |
| 3 | `dedupe` | One copy of recipes with the same title and ingredients | 2,092,975 | 5 s |
| 4 | `pool` | A varied 60,000-recipe pool from cheap keyword guesses | 60,000 | 6 s |
| 5 | `enrich` | Time, servings, nutrition, diet flags, cuisine, meal type, description | 60,000 | 14 min |
| 6 | `select` | The catalog, balanced across cuisines and meal types | 30,000 | 1 s |
| 7 | `index` | Embeds each recipe with `bge-m3` into Qdrant | 30,000 | 10 min |
| 8 | `report` | The data-quality report, `data/catalog/quality_report.md` | | 1 s |

How the missing fields are worked out:

| Field | Method |
|---|---|
| `total_minutes` | Durations read from the directions plus a preparation estimate. **Unknown** (no number) when the directions cook or wait without a duration, give a duration without an amount, or a main dish cooks nothing: 15% of recipes. A lasagna that bakes "until bubbly" is not listed at 13 minutes |
| `servings` | Stated in the recipe (7%), else total weight ÷ 400 g (89%), else 4 |
| `kcal`, `protein_g`, `carbs_g`, `fat_g` | Each ingredient line parsed into quantity, unit and name, matched to a USDA food (1,500 names mapped, 85% of occurrences), converted to grams. Unknown below 70% matched |
| `low_carb`, `vegetarian`, `dairy_free` | At most 20 g of carbohydrates per serving; keyword rules over the ingredients |
| `cuisine`, `meal_type` | Keyword rules combined with embedding similarity; 84% and 72% right against 100 hand labels |
| `description` | A template: "Italian main dish made with tomatoes, olive oil and garlic, cooked in a skillet, ready in about 12 minutes." |

Results: nutrition known for 96.3% of recipes and time for 84.9%; 7,297 low-carb,
14,652 vegetarian, 12,580 dairy-free; 2,640 low-carb Italian dinners, 749 of them ready
in 30 minutes or less. The dataset version, the embedding model revision, the USDA
release and the seed are pinned in `src/tastyai/data/settings.py`. Details: designs of
`add-recipe-data-pipeline` and `fix-unreliable-total-time`.

## 4. Search over the vector database

`RecipeSearch` embeds the query with `bge-m3` and ranks the catalog by meaning in a local
Qdrant collection (no server). The hard filters are part of the same query, so every
result meets them: `max_total_minutes`, `max_carbs_g`, `max_kcal`, `low_carb`,
`vegetarian`, `dairy_free`.

- **Unknown is never a match.** A time limit never returns a recipe whose time is
  unknown, and a nutrition limit never one whose nutrition is unknown.
- **Cuisine is not a filter.** The query text carries it, and a wrong label (16% of them)
  would hide a good recipe.
- **Multilingual.** The embedding model maps "cena italiana baja en carbohidratos" next
  to English recipes, so the catalog stays in English.
- **Fast enough:** a median of about 160 ms per query, embedding included.

Qdrant's local mode was chosen over a server because there is no Docker on the target
machine and 30,000 points are well within its range.

## 5. The recipes MCP server

The agents never import the search code. One server process (`tastyai-mcp`) loads the
embedding model and opens the index once, and offers three tools over the
[Model Context Protocol](https://modelcontextprotocol.io):

| Tool | Inputs | Returns |
|---|---|---|
| `search_recipes` | `query` (any language), the six filters, `limit` (1 to 25) | Recipes, best first, without ingredients and directions, and a count |
| `get_recipe` | `recipe_id` | The complete record: ingredients, directions, link, time, servings, nutrition, flags |
| `compare_recipes` | 2 to 5 `recipe_ids` | Each recipe's values, and the ids of the fastest, fewest carbs and fewest calories |

- **Structured output:** every tool returns named fields, so an agent reads
  `total_minutes` as a number instead of parsing a sentence.
- **Errors an agent can act on:** an unknown id, a limit out of range or too few ids
  return a message the model can correct; the server keeps running. Nothing found is an
  empty list, not an error.
- **Why MCP:** the tools are defined once, typed, and could be used by any MCP client;
  the process boundary keeps the 2 GB model and the index lock out of the agents.

## 6. The agents

Two agents, both LangGraph graphs, both calling their models through OpenRouter.

| | Orchestrator | Search agent |
|---|---|---|
| Job | Decide what each message needs, keep the state, write the reply | Find the recipes that fit a brief |
| Sees | The last 12 messages and the state: preferences, recipes shown, the recipe chosen, what is remembered | Only the brief: a description, limits, diet, ingredients to avoid, ids to leave out |
| Shape | A fixed graph: understand, then one branch | A loop: the model picks each step after reading the last result |
| Limit per message | 3 model calls, 1 search, 2 translation calls, 1 image of 2 requests | 8 steps |

### 6.1 The orchestrator: one turn as a graph

```mermaid
flowchart TD
    start([message]) --> understand["understand<br>1 model call: action, preferences,<br>language, ids, aspect"]
    understand -->|answer, ask, decline| respond
    understand -->|search| search["search<br>brief by code, search agent,<br>1 call for two sentences"]
    understand -->|present| present["present<br>get_recipe, full recipe by code"]
    understand -->|compare| compare["compare<br>compare_recipes, values by code,<br>1 call for two sentences"]
    understand -->|memory| memory["memory<br>show or forget, by code"]
    respond --> localize
    search --> localize
    present --> localize
    compare --> localize
    memory --> localize
    present --> illustrate["illustrate<br>image function"]
    localize["localize<br>translate and check,<br>when not in English"] --> remember["remember<br>save what changed, by code"]
    remember --> done([reply])
    illustrate --> done
```

1. **Understand** (one model call) returns a typed record: the action, the complete
   updated preferences in English, the language of the message, for a search the number
   of recipes asked for ("show me five"), and for a comparison the ids and the aspect.
   "Something quicker" becomes a time limit below the fastest recipe shown, which code
   works out and gives to the model. "Something with beef?" after a list is a new
   search, even when a recipe shown has beef. A message that names a meal ("what can
   I make for dinner?") is enough to search; a clarifying question is only for one
   that names no meal, dish or ingredient ("I'm hungry").
2. **One branch** does the work. `respond` covers a greeting, a single clarifying
   question and declining what is not about food.
3. **Localize** translates a reply written by code when the conversation is not in
   English ([6.5](#65-language)).
4. **Illustrate** runs at the same time as localize, only after a recipe was presented
   ([6.6](#66-recipe-image)).
5. **Remember** saves the diet, ingredients to avoid, language and recipe chosen when
   one changed ([6.7](#67-memory-across-sessions)).

The orchestrator is a workflow, not a free agent, on purpose: the possible turns are
known, and a fixed graph bounds the cost and makes every turn traceable step by step.

### 6.2 The search agent: the agentic part

```mermaid
flowchart LR
    brief([brief]) --> model["model<br>chooses the next step"]
    model -->|tool calls| tools["tools<br>search_recipes, get_recipe,<br>compare_recipes, over MCP"]
    tools --> model
    model -->|submit ids with reasons| finish["finish<br>code checks every id"]
    finish --> result([result])
```

The model decides what to search, with which words and filters, reads the results, and
searches again with other words or a looser limit until it has enough; then it submits
recipe ids with a reason each. Code then checks the submission: an id the tools never
returned is dropped, a recipe that breaks a diet flag is dropped, when the person avoids
an ingredient each proposed recipe is fetched with `get_recipe` and checked for it,
recipes already shown are dropped, and any
limit the agent loosened is worked out and reported in the reply. The search agent sees
only the brief, never the conversation, so the same brief always means the same job.

### 6.3 One turn, end to end

The demo's second message, "¿Tienes algo más rápido?", in a Spanish conversation:

```mermaid
sequenceDiagram
    participant P as Person
    participant O as Orchestrator
    participant S as Search agent
    participant M as MCP server
    participant R as OpenRouter
    participant T as Tracer / LangFuse
    P->>O: ¿Tienes algo más rápido?
    O->>R: understand (state, messages)
    R-->>O: action search, low_carb, max 13 min, language es
    O->>S: brief (English, filters, ids shown)
    S->>R: next step?
    R-->>S: search_recipes("quick low-carb Italian dinner", max 13)
    S->>M: search_recipes
    M-->>S: recipes
    S->>R: next step?
    R-->>S: submit ids with reasons
    S-->>O: result (recipes, values from the tools)
    O->>R: two sentences around the list
    O->>O: reply written by code, in English
    O->>R: translate into Spanish
    O->>O: check lines, numbers, titles, links
    O->>O: remember (nothing changed)
    O-->>P: reply in Spanish
    O-)T: one trace: steps, 5 model calls, tokens, cost
```

Measured with the real models: 7.4 s, 5 model calls, 13,717 input and 1,114 output
tokens, $0.0019.

### 6.4 Comparison questions

"Which of the two has fewer calories?" is answered without a new search. The understand
step returns the action `compare`, the ids meant ("the first", "the lasagna", "these")
and the aspect. Code drops ids that were never shown, calls `compare_recipes` (or
`get_recipe` for one recipe), and writes each value, which is best and by how much. One
model call writes a sentence before and after; a sentence with a digit is replaced by a
fixed one, so every number is the catalog's. A recipe with unknown time is "time not
stated" and left out of "which is quicker". Taste or price: the assistant says it has no
such data and lists what it can compare. A comparison costs half a search turn.

### 6.5 Language

The understand step, which reads every message anyway, also returns its language as a
two-letter code, so detection costs no extra call. The language is kept in the state by
code: it follows the person, and a message with no language ("ok", "2", a recipe title)
changes nothing. Preferences always reach the search in English ("sem cogumelos" becomes
the ingredient `mushrooms`), so the English catalog and the ingredient check work in
every language.

| Reply | Written by | In another language |
|---|---|---|
| Greeting, clarifying question, declining | The model | Written directly in the language |
| Suggestions, full recipe, comparison, welcome | Code, in English | One model call translates it; code checks it |

The check compares the translation with the English reply line by line: the same lines,
the same numbers on each line, every title and link letter for letter, and no line left
in English. A failed translation is tried once more with the failing lines named. When
both tries fail, the one that failed on fewer lines is sent, if they are at most a third
of its lines, with those lines in English, as code wrote them: a recipe in Portuguese
with one direction in English, never a direction with a wrong number. With more failing
lines, or a line added or left out, the person gets the English reply, which is correct.
The turn reports how many lines stayed in English. A reply over 6,000 characters (a few
very long recipes) is not translated and is sent in English. Titles and quantities stay
in English, because they are the catalog's and the person uses them to choose.

### 6.6 Recipe image

When a recipe is chosen and presented, a **function** makes one picture of the dish.
It is not an agent, because nothing is decided (the moment, the input and the work are
fixed), and not an MCP tool, because no model should choose when to spend money on a
picture.

- **The description is written by code** from the catalog record: the title, the first 8
  ingredient names, and the cuisine when it was detected. The directions are never sent:
  they are free text written by strangers.
- **The request:** OpenRouter's image API, `black-forest-labs/flux-3-image-klein`, 4:3,
  PNG, $0.008 known in advance, at most 2 requests and 60 seconds.
- **The check:** a complete PNG with a shorter side of at least 512 pixels; anything else
  is not stored.
- **One image per recipe:** `data/images/<recipe id>-<key>.png`. Choosing it again, in any
  session or language, costs nothing.
- **A failed image never changes the reply:** the recipe is sent, and the turn reports
  why (network, provider, no credit, refused, invalid image, timeout).

![The picture generated for the recipe "Quick And Easy Chicken Parmesan"](docs/images/quick-and-easy-chicken-parmesan.jpg)

### 6.7 Memory across sessions

| | Conversation state | Memory of the person |
|---|---|---|
| Holds | Messages, preferences, recipes shown, recipe chosen, language | Diet restrictions, up to 20 ingredients to avoid, language, the last 10 recipes chosen, a line for each of the last 5 sessions |
| Lives | In the orchestrator's graph | One SQLite file, `data/memory/memory.sqlite3` |
| Lasts | One session | Until the person asks to forget; older recipes and sessions drop off past those limits |
| Written | Every step | The remember step, when a value changed |

- **Typed values, copied by code.** No model summarizes a session: a summary would cost a
  call, could state a preference the person never gave, and code could not apply
  "vegetarian" from a sentence to a search.
- **Used before the first message:** the remembered restrictions become preferences of
  the new session, so the first search applies them; "the recipe I chose last time"
  can be presented again.
- **Visible and deletable:** a returning person is welcomed with what is remembered;
  "what do you remember about me?" lists it; "forget what you know about me" deletes it.
- **Why not the LangGraph checkpointer:** it keeps the whole transcript (67,321
  characters for 3 turns, against 515 here) and restores a session instead of telling a
  new one who the person is.
- **A memory failure never breaks a turn:** an unreadable file gives the session of a new
  person, and nothing is saved over it in that session; a failed save is tried again by
  the next turn.

## 7. What the model decides and what code guarantees

A model can ignore an instruction, so every rule that must always hold is code. The
evaluation's rules ([9](#9-the-evaluation-suite)) check the most important ones on every
run.

| Area | Rule | How it is enforced |
|---|---|---|
| Facts | Only recipes the tools returned | The search agent records every tool result; any other id is dropped |
| | Times, servings and nutrition are the catalog's | Copied from tool results; the model never writes them |
| | The full recipe is exact | Ingredients and directions written out by code from `get_recipe` |
| | Numbers in a comparison are the catalog's | Values from the tools, differences by code; a model sentence with a digit is replaced |
| | A time the catalog does not know is never shown | Code writes "time not stated"; the model sees no number |
| Constraints | Diet restrictions are never loosened | Recipes that break a flag are dropped, whatever the model proposes |
| | Ingredients to avoid | Code fetches each proposed recipe and looks for the word, singular and plural |
| | Recipes already shown are not repeated | Their ids go in the brief and are dropped from the result |
| | Loosened limits are said | Worked out by comparing the recipes with the brief, and stated in the reply |
| | The number of recipes asked for | The model reads it ("show me five"); code keeps it between 1 and 5 for that search only, trims the result to it, and says when fewer were found |
| Cost | A turn has a maximum cost | Limits per turn: 3 orchestrator calls, 2 translation calls and 2 image requests, retries included; 8 search agent steps, each of whose calls may be retried once |
| | Tokens and cost are the service's | Read from each answer, never estimated; a missing cost makes the total "at least" |
| Language | A translated reply holds the same facts | Lines, numbers, titles and links compared with the English reply; a line that fails twice is sent in English, as code wrote it |
| | The conversation language | Kept by code; an empty or invalid value from the model changes nothing |
| Image | An image only for a recipe presented | A fixed step of the graph after the full recipe; no model decides it |
| | No free text of a recipe reaches the image model | The description is built from the title, ingredient names and cuisine |
| Memory | Only named values are remembered | The save takes seven typed values from the state; no message is stored |
| | Forgetting deletes | Code deletes every row of the person; the model only recognizes the request |
| | One person never gets another's memory | Names are restricted and every query is by name |
| Tracing | Tracing never changes a conversation | Every call to the tracing package is guarded; a failure is logged once |
| | No key is recorded | Keys go only into request headers, which are never recorded |
| Evaluation | A fact is never left to the judge | Diet, avoid, time, numbers and the full recipe are checked in code |
| | An untrusted judge decides nothing | 16 calibration examples first; under 14 in band, its scores are reported, not used |

## 8. Observability: tracing

Each turn is recorded as a tree, always (also with tracing off, so every turn can report
what it used), and sent to LangFuse as one trace when the two LangFuse keys are set.

```
turn                                  the message -> the reply
├─ understand
│   └─ orchestrator-understand        model call
├─ search
│   ├─ search-agent-run               the brief -> the result
│   │   ├─ search-agent               model call
│   │   ├─ search_recipes             tool call over MCP
│   │   ├─ search-agent               model call
│   │   └─ get_recipe                 tool call (the ingredient check)
│   └─ orchestrator-reply             model call
├─ localize
│   └─ orchestrator-translate         model call, only when translated
└─ remember
```

| Record | LangFuse type | Holds |
|---|---|---|
| Turn | agent | Message, reply, action, language, image and memory status, totals |
| Step (graph node) | chain | What the step decided |
| Search agent run | agent | The brief, the recipes returned, its steps |
| Model call | generation | Messages, answer, model, input and output tokens, cost |
| Tool call | tool | Arguments and result, or the error |
| Image | generation | The description, the file, the requests, the cost |

- **Sessions:** every trace of a conversation carries its session id (and the person's
  name when there is a memory), so LangFuse shows a conversation as one session.
- **Recorded by hand, not with LangFuse's LangChain callback:** the callback does not
  see tool calls over MCP or the image request, names every call `ChatOpenAI`, and
  prices calls from its own table instead of the cost OpenRouter reports. Five places
  record instead (model calls, recipe tools, the image function, the search agent, each
  graph node), found through a context variable; a test fails if a graph node is not
  recorded.
- **Cost:** from each OpenRouter answer, in US dollars, never estimated.
- **Privacy:** `TASTYAI_TRACE_CONTENT=off` sends only names, models, tokens, cost, times
  and statuses. Keys are never recorded.
- **Overhead:** none measurable per turn; the keys are checked while the tools start
  (1.2 s), and sending at the end takes 0.3 s.
- **In the terminal:** `--metrics` prints, after each reply,
  `[7.4 s | 5 model calls | 13,717 input and 1,114 output tokens | $0.0019 | 1 tool call]`.

The evaluation adds **scores** to the same traces ([9](#9-the-evaluation-suite)).

## 9. The evaluation suite

`tastyai-eval` holds a fixed set of conversations with the real assistant, checks every
reply in code, has a second model judge it, records every result as a score on the
LangFuse traces, and compares the run with a saved baseline. It is the regression suite
to run before a change to a prompt or a model ships.

```mermaid
flowchart LR
    cases[("evals/cases.yaml<br>20 cases, 52 turns")] --> runner
    ecat[("evals/catalog.parquet<br>600 recipes")] --> runner
    runner["runner<br>the real assistant,<br>one memory per case"] --> checks["checks in code<br>7 rules, 9 expected behaviours"]
    runner --> judge["judge<br>openai/gpt-6-luna<br>4 criteria, reason then score"]
    calib[("evals/calibration.yaml<br>16 examples")] --> judge
    checks --> report["report.md, report.json"]
    judge --> report
    base[("evals/baseline.json")] --> verdict{"regression?"}
    report --> verdict
    checks -.scores.-> lf{{"LangFuse<br>environment: evaluation"}}
    judge -.scores.-> lf
```

**The cases.** 20 conversations, 52 turns, in English, Spanish and Portuguese: the
assignment's demo in the three languages, diet restrictions, ingredients to avoid, a time
limit, vague requests, a request nothing fits, comparisons of two and three recipes,
"the third one", a change of language, a greeting, an off-topic question, memory over two
and three sessions, an image, "show me five". Each message says what the person states
and what is expected of the turn.

**The evaluation catalog.** 600 recipes committed to git: the 548 the cases' searches
find on the full index and 52 seeded distractors. Every run, here and in CI, searches the
same recipes, so results change only when the assistant does; its index is built in
about a minute at the start of the first run.

**Deterministic checks in code.**

| Rule (one failure is a regression) | Fails when |
|---|---|
| `rule.from_catalog` | A recipe shown, compared or presented is not in the catalog |
| `rule.diet` | A recipe shown lacks a diet the person stated |
| `rule.avoid` | A recipe shown has an ingredient the person said to avoid |
| `rule.max_minutes` | A recipe shown is longer than the person's limit, or has no known time |
| `rule.full_recipe` | A presented recipe misses an ingredient line or a direction |
| `rule.numbers` | A number with a unit of time, calories or grams is not a value of the turn's recipes |
| `rule.limits` | The turn made more model calls than its limits allow |

The rules read what the person *stated*, not the brief the model wrote: a model that
drops "vegetarian" from its brief shows meat to a vegetarian, and that is what they
catch. **Expected behaviours** (compared as a pass rate, with a tolerance) check the
action of the turn, the number of recipes, "quicker", the recipes compared or chosen by
position, memory remembered or forgotten, and the language of the reply (a count of
common words that abstains when unsure).

**LLM-as-a-judge.** `openai/gpt-6-luna`, another family than the assistant so it does
not favour replies written like its own, scores each turn from 1 to 5, giving its reason
first, through a structured output record:

| Criterion | Judges | On |
|---|---|---|
| relevance | The recipes fit what was asked | Turns that show recipes |
| faithfulness | Every fact matches the catalog data it is shown | Turns that show, compare or present recipes |
| language | The person's language, reading naturally | Every turn |
| conversation | It answers what was asked, without detours | Every turn |

The judge sees the case, what the person stated, the conversation, the reply and the
catalog data of the turn's recipes, never the assistant's prompts or the checks' results.
A judgement it cannot give is **missing**, never low. Before each run it scores **16
hand-written calibration examples** (a good and a bad reply per criterion, the bad ones
fluent and right on every other criterion); it is trusted when 14 land in their band.

**Scores on the traces.** The run's traces are in the LangFuse environment `evaluation`,
tagged `eval`, `run:<id>` and `case:<id>`:

| Score | On | Value, comment |
|---|---|---|
| `check.<name>` | The turn's trace | Passed or failed, why it failed |
| `judge.<criterion>` | The turn's trace | 1 to 5, the judge's reason |
| `case.passed`, `case.cost_usd` | Each session of the case | The verdict and the cost of the case |

**Regression.** Against `evals/baseline.json`, over the cases of the run only, a run is a
regression when a rule failed; the expected-behaviour pass rate is more than 10 points
lower; with a trusted judge (and at most a tenth missing) a criterion's mean is more than
0.3 lower; or the cost is more than 25% higher. The models vary between runs, hence the
tolerances; rules have none. Flips (an expected behaviour that changed) are always
listed. A run stops before its next case at its cost cap ($0.75 by default).

**Measured** on 2026-12-18, every case with the judge. The first two runs are before the
fixes of `2026-12-18-fix-evaluation-findings`, the third after them, and the fourth after
`2026-12-18-fix-meal-request-search`; the fourth is the current baseline:

| | First run | Second run | After the first fixes | After the meal rule (baseline) |
|---|---|---|---|---|
| Cost | $0.132 (assistant $0.101, judge $0.013, images $0.016, calibration $0.002) | $0.121 | $0.128 | $0.127 (assistant $0.096, judge $0.013, images $0.016, calibration $0.002) |
| Time | 311 s | 263 s | 272 s | 271 s |
| Rules | 167/167 | 167/167 | 165/165 | 170/170 |
| Expected behaviour | 137/141 (97.2%) | 136/140 (97.1%) | 139/141 (98.6%) | 141/141 (100%) |
| Relevance, faithfulness, language, conversation | 4.74, 4.33, 4.73, 4.46 | 4.78, 4.44, 4.88, 4.40 | 4.77, 4.07, 4.96, 4.60 | 4.82, 4.14, 4.94, 4.71 |

The judge placed 16 of 16 calibration examples in their band in each run, and no run is
a regression. With the diet removed from the search brief (a known-bad change, patched in
memory), the run is a regression and `rule.diet` names the five turns that showed meat
to a vegetarian.

**What the runs found, and what changed.** Before the fixes, some Spanish and Portuguese
translations of a full recipe failed their number check on one line ("metade" for
"1/2") and the whole reply was sent in English; "show me five" showed three; and once,
"Something with beef?" after a list was taken as a comparison. After the fixes, measured
in three runs of the five cases concerned and in the full run: every full recipe was
sent in the person's language, once with 1 of 27 lines in English; "show me five" showed
5 each time; "Something with beef?" was a search each time. The faithfulness mean is
lower, and its reasons are about the descriptions the model writes for each recipe
("served over rice" when the catalog lists no rice), plus the one line left in English;
that is not what this change touched, and it stays within the regression tolerance of
the judge's means. One flip went the other way: after "forget me", "¿Qué puedo cenar
hoy?" got a clarifying question instead of a search, in every run. The prompt had no rule
for a message that names only a meal, and small edits elsewhere in it flipped the
answer; even the prompt from before the fixes asked. A rule now says that a named meal,
dish or ingredient is enough to search, with examples that are not the evaluation's
sentence. The turn has been a search in every run since, "Something nice." and "Tengo
hambre." still get their one question, and the full run passed every expectation.

| Exit status of `tastyai-eval run` | When |
|---|---|
| 0 | Not a regression |
| 1 | A regression |
| 2 | Cannot start: no model key, an invalid case file, an unknown case, no evaluation catalog |
| 3 | The recipe tools cannot start |
| 5 | The cost cap stopped the run |

## 10. Models, limits and cost

| Role | Model (via OpenRouter) | Variable |
|---|---|---|
| Orchestrator | `anthropic/claude-haiku-5.5` ($0.10 / $0.50 per million input / output tokens) | `TASTYAI_ORCHESTRATOR_MODEL` |
| Search agent | `anthropic/claude-haiku-5.5` | `TASTYAI_SEARCH_MODEL` |
| Translation | The orchestrator's model | `TASTYAI_TRANSLATION_MODEL` |
| Image | `black-forest-labs/flux-3-image-klein` ($0.008 per image) | `TASTYAI_IMAGE_MODEL` |
| Judge | `openai/gpt-6-luna` (same price, another family) | `TASTYAI_JUDGE_MODEL` |
| Embeddings | `BAAI/bge-m3`, local, pinned revision | |

Hidden reasoning is off (it added about 200 output tokens to every call and cut replies
at the 500-token limit), and the temperature is 0 for every model call and the judge.

| What | Model calls | Cost |
|---|---:|---:|
| A search turn | 4 to 5 | about $0.0016 |
| A comparison turn | 2 | about $0.0007 |
| A translation | 1 | about $0.0002 |
| A picture | 1 request | $0.008 |
| The demo in Spanish: request, quicker, comparison, choice with image | 16 | $0.0147 |
| A full evaluation run, with the judge | about 270 (200 by the assistant) | about $0.13 |

The understand call sends about 4,300 input tokens of prompt and state (4,262 for
"hello"), so the input side dominates; a cheap, fast model with code doing the exact work is what keeps a turn
near a fifth of a cent.

## 11. State and storage

| Data | Where | In git |
|---|---|---|
| Raw dataset, interim stage files | `data/raw/`, `data/interim/` | No |
| The catalog | `data/catalog/recipes.parquet` | No (the quality report is) |
| The search index | `data/index/qdrant/` | No |
| Conversation state | In memory, in the orchestrator's graph | |
| Memory of each person | `data/memory/memory.sqlite3` | No |
| Images | `data/images/` | No |
| Traces and scores | LangFuse Cloud (30 days on the free plan) | |
| Evaluation cases, catalog, calibration, baseline | `evals/` | Yes |
| Evaluation runs and index | `data/evals/` | No |
| Keys | `.env` (template: `.env.example`) | No |

## 12. When something fails

| Failure | What happens |
|---|---|
| A model call fails | Retried once, then a short apology, in English; the state is kept |
| A model returns output that does not match its record | The understand step: sent back once with the reason. The sentences around a list or a comparison: fixed sentences instead |
| A reply is cut at the token limit | Sent back, never read as "nothing found" |
| Nothing fits the request | The search agent loosens a limit and the reply says which; or says nothing was found |
| A translation fails its check twice | The failing lines are sent in English, the rest translated; with more than a third failing, the whole English reply |
| A reply is over 6,000 characters | Sent in English, without a translation call |
| The image fails | The recipe is sent without it, with the reason reported |
| The memory cannot be read | A new person's session, and nothing is saved over the file |
| The memory cannot be saved | The save is tried again next turn |
| The recipe tools stop | The search is reported as not possible; the evaluation restarts them for the next case |
| Tracing fails | Logged once; the conversation is unchanged |
| The judge fails | The judgement is missing; too many missing and the means are not compared |

## 13. Tests and continuous integration

1,016 tests, at least one per scenario in the specs. A plain `pytest` runs 989 of them and
spends nothing:

- **962 need no dataset and no key.** Models are replaced by a scripted model that
  returns prepared replies and tool calls; the recipe tools run on a small index built
  from a fixture of 1,015 recipes; the image service, the LangFuse service and the
  OpenRouter answers are stand-ins on this machine. They include the whole evaluation
  with stand-ins, the two workflows read as files, and the five translations the
  evaluation saw sent in English, as LangFuse recorded them.
- **27 need the full catalog** (`full_data`): the real catalog, index and MCP server.
- **27 call the real services** (`live`, about seven cents): conversations in three
  languages, memory over two sessions, an image, traces read back from LangFuse, one
  evaluated case whose scores are read back, "show me five", "something with beef?" and
  "what can I make for dinner?".

| Workflow | Runs | Does |
|---|---|---|
| `.github/workflows/tests.yml` | Every push and pull request | The 962 free tests; no secret; CPU PyTorch; pip and model caches |
| `.github/workflows/evaluation.yml` | Started by hand (cases, judge, cost cap as inputs) | `tastyai-eval run`; the report on the run's page; the run folder kept 30 days; fails on a regression; never two at once |

The evaluation is started by hand because each run costs money and most pushes do not
change a prompt or a model. One line under `on:` runs it on the pull requests that touch
`src/tastyai/agents/` or `settings.py`:

```yaml
  pull_request: {paths: ["src/tastyai/agents/**", "src/tastyai/data/settings.py"]}
```

The workflow needs the repository secret `OPENROUTER_API_KEY`;
`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` are optional.

## 14. Setup and running

Requirements: Python 3.12 and about 8 GB of free disk. No Docker. An OpenRouter key for
the assistant; LangFuse keys only for tracing.

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/python -m nltk.downloader -d .venv/nltk_data averaged_perceptron_tagger_eng
```

(With a certificate error on macOS, put `SSL_CERT_FILE=$(.venv/bin/python -m certifi)` in
front.) Download the pinned dataset (2.3 GB) and build the catalog and index (about 25
minutes; `bge-m3`, 2.1 GB, downloads on first use):

```bash
mkdir -p data/raw && curl -L -o data/raw/RecipeNLG.csv https://huggingface.co/datasets/Mahimas/recipenlg/resolve/38412addeaba309879c96f3129c47cb2f3d53791/RecipeNLG.csv
```

```bash
.venv/bin/tastyai-data run all
```

Put the keys in `.env` (ignored by git):

```bash
cp .env.example .env
```

Talk to the assistant (it starts the MCP server itself):

```bash
.venv/bin/tastyai-chat --metrics
```

| Option | Effect |
|---|---|
| `--user NAME` | Whose memory to use (default `default`) |
| `--forget` | Delete what is remembered for `--user` and stop |
| `--no-memory`, `--no-images`, `--no-tracing` | Run without that part |
| `--open-images` | Open each picture with the system viewer |
| `--metrics` | Time, calls, tokens, cost and tool calls after each reply |
| `--verbose` | Every model call and image request |

Evaluate:

```bash
.venv/bin/tastyai-eval run
```

```bash
.venv/bin/tastyai-eval run --cases demo-es,avoid-pt --no-judge
```

```bash
.venv/bin/tastyai-eval calibrate
```

`--write-baseline` replaces the baseline after a complete run with no failed rule;
`--max-cost` changes the cap. Test:

```bash
.venv/bin/pytest -q
```

```bash
.venv/bin/pytest --live -m live -s
```

Other commands: `tastyai-data run <stages>` reruns some pipeline stages;
`tastyai-mcp` starts the MCP server alone; `tastyai-eval build-catalog` rebuilds the
evaluation catalog from the full index.

## 15. Project layout

```
src/tastyai/data/              The pipeline, the search, the settings (pinned versions, thresholds)
  read clean dedupe pool       Stages 1-4
  enrich/                      Stage 5: time, nutrition, USDA mapping, diet, labels, description
  select index report          Stages 6-8
  search.py                    Search and lookup by id
src/tastyai/recipes_mcp/       The MCP server and its three tools
src/tastyai/agents/
  orchestrator.py              The orchestrator graph and the conversation state
  search_agent.py checks.py    The search agent's loop and the code that checks its submissions
  comparison.py render.py      Comparison answers; replies written by code
  language.py                  The language, the translation and its check
  image.py memory.py           The image function; the memory store
  llm.py prompts.py records.py Model calls (counted, recorded), prompts, typed records
  tracing.py tools.py          The trace records and LangFuse sink; the MCP connection
  cli.py                       tastyai-chat
src/tastyai/evals/             Cases, evaluation catalog, checks, language guess, judge, runner, report, tastyai-eval
evals/                         Cases, calibration examples, the evaluation catalog, the baseline
openspec/specs/                The nine capabilities' requirements and scenarios
openspec/changes/archive/      The twelve changes: proposal, design, tasks, spec deltas
.github/workflows/             The free tests on every push; the evaluation by hand
tests/                         1,016 tests and their fixtures and stand-ins
```

## 16. How it was specified

Each piece was a change in OpenSpec: a proposal, spec deltas with scenarios, a design
with numbered decisions and the alternatives rejected, and a task list in which each task
was ticked only when its check passed. Archiving merged the deltas into
`openspec/specs/`.

| Change | What it added | Decisions | Tasks |
|---|---|---|---|
| `2026-12-15-add-recipe-data-pipeline` | The catalog and the index | D1–D15 | 50 |
| `2026-12-16-add-recipes-mcp-server` | The three tools over MCP | D1–D10 | 34 |
| `2026-12-16-add-conversation-agents` | The orchestrator and the search agent | D1–D16 | 56 |
| `2026-12-16-add-recipe-comparison` | Comparison questions | D1–D12 | 37 |
| `2026-12-16-fix-unreliable-total-time` | Unknown time instead of a wrong one | D1–D12 | 62 |
| `2026-12-17-add-language-detection` | The person's language, translation and its check | D1–D14 | 65 |
| `2026-12-17-add-recipe-image` | The picture of the chosen recipe | D1–D16 | 73 |
| `2026-12-17-add-session-memory` | Memory across sessions | D1–D19 | 76 |
| `2026-12-17-add-tracing` | Traces in LangFuse and usage per turn | D1–D17 | 66 |
| `2026-12-17-add-evaluation-suite` | Checks, judge, scores, baseline, CI | D1–D17 | 57 |
| `2026-12-18-fix-evaluation-findings` | Translations sent in part, the number of recipes asked for, "something with beef?" | D1–D9 | 34 |
| `2026-12-18-fix-meal-request-search` | A named meal is enough to search | D1–D3 | 11 |

The capabilities: `recipe-catalog`, `recipe-search`, `recipes-mcp`, `recipe-agent`,
`conversation-orchestrator`, `recipe-image`, `session-memory`, `conversation-tracing`,
`conversation-evaluation`. Every threshold in the code is a named constant in
`settings.py` that points back to its design decision.

## 17. Known limitations

- **Nutrition and servings are estimates.** An ingredient with no quantity ("lasagna
  noodles") adds almost nothing, so carbohydrates can be understated and a recipe flagged
  low-carb wrongly; 89% of servings come from total weight.
- **Time is read from text.** 15% of recipes have none and never match a time limit; a
  recipe that states some durations but not all is listed too short.
- **Labels are imperfect** (cuisine 84%, meal type 72%), which is why neither is a hard
  filter.
- **A harmless change fails the translation check** ("metade" for "1/2", "dos" for "2"),
  and that line is then sent in English. A recipe can have one direction in English in
  the middle of a Spanish reply.
- **The picture can be wrong** (another dish, an ingredient the recipe lacks); code checks
  that it is a picture, not what it shows.
- **The memory trusts a name.** Anyone on the machine can use another person's name; a
  hosted service would need accounts.
- **The evaluation catalog holds mostly recipes that fit the cases,** so a dropped
  low-carb filter can go unnoticed where few non-low-carb recipes match; the vegetarian
  cases catch a dropped diet.
- **Qdrant local mode** warns above 20,000 points; a larger catalog would need the Qdrant
  server.
- **The interface is the terminal.** There is no web chat.
