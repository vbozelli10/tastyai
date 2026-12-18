# Proposal

## Why

The evaluation suite's first three full runs found three faults in the
assistant that its own tests did not show. Each one changes what a person sees in
the demo conversation or in the assignment's example requests.

- **Whole replies sent in English.** In five turns over three runs, a Spanish or
  Portuguese reply was sent in English. The translation check turned down every
  one of them, both tries, for a single line each time. Read back from the
  traces, those lines were translated well:
  - "pour 1/2 of the cream" became "despeje metade do creme" (half, as a word);
  - "1/2 a cup at a time" became "de 1/2 taza en 1/2 taza" (the number twice);
  - "9 oz. pkg." became "1 paq. de 9 oz." (an added 1);
  - "Mexican Magic skillet dinner", a title used again inside a description,
    became "cena mexicana Magic en sartén".

  The second try returned the same line each time. One line that cannot be
  checked sends a whole recipe of 25 lines in English.
- **"Show me five" shows three.** The search brief has a number of recipes
  wanted, from 1 to 5, but nothing sets it. Every search asks for the default 3,
  in all three runs, although the catalog holds 38 quick breakfasts.
- **"Something with beef?" answered as a comparison.** After a list that held
  one beef recipe, the assistant described that recipe instead of searching for
  new ones, in one run of three. The prompt names "less carbs" as a search, but
  gives no example of asking for an ingredient.

## What Changes

- **A translation that fails on a few lines is still sent.** After the second
  try, when the translation has the same lines as the English reply and at most
  a third of them fail the check, it is sent with each failing line in English,
  as code wrote it. Otherwise the whole English reply is sent, as before. A line
  is never sent with a fact the English line does not have.
- **A title counts once per line.** A line passes the title check when it holds
  the title at least once. Before, it had to hold it as many times as the
  English line.
- **The translation prompt names the cases that failed.** A fraction stays a
  fraction ("1/2", never "half"), a number is not repeated or added, and a title
  stays as written wherever it appears.
- **The turn reports how many lines stayed in English.**
- **The person can ask for a number of recipes.** The understand step returns
  the number asked for in the message, if any. Code keeps it between 1 and 5,
  and the search brief carries it. The number applies to that search only; the
  next search shows 3 again unless the person asks again. A reply that shows
  fewer recipes than were asked for says so, and so does one where more than 5
  were asked for.
- **"Something with X?" is a search.** The understand prompt and the spec name
  a request for an ingredient or a dish after a list as a request for new
  recipes.
- **The baseline is written again** after a full run, because the expected
  behaviour's pass rate and the cost both move.

The number check itself stays as strict as it is: every number of a line, as
many times as the English line has it. That a translation which writes
"metade" is not sent is the price of that check; it now costs one line, not the
reply.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `conversation-orchestrator`: the fallback to English works line by line; the
  title check counts once per line; the language report gives the lines left in
  English; the number of recipes asked for reaches the brief and the reply;
  "something with X?" is a search.

## Impact

- **Code:**
  - `src/tastyai/agents/language.py`: the check per line, the choice of lines
    to keep in English, the result of a translation.
  - `src/tastyai/agents/prompts.py`: the translation prompt and its retry, the
    understand prompt (the number asked for, "something with X?").
  - `src/tastyai/agents/records.py`: the number asked for in the understand
    record and in `build_brief`.
  - `src/tastyai/agents/orchestrator.py`: the brief, the reply when fewer or
    more were asked for, the turn's report.
  - `src/tastyai/agents/render.py`: the sentence on the number of recipes.
  - `src/tastyai/data/settings.py`: the share of lines that may stay in English.
- **Specs:** `conversation-orchestrator`: three requirements modified
  (the brief, the fallback to English, the language report), one replaced (the
  number of recipes suggested) and two added (a translation sent in part, a
  request for a kind of food is a search).
- **Evaluation:** `evals/baseline.json` is written again. The cases are not
  changed: `quantity-en` already expects 5 recipes.
- **Cost:** about 270 more input tokens on every understand call, for the new
  field and its examples (measured), and about 90 more on each translation call.
  No new model call.
- **Unchanged:** the search agent, the recipe tools, the catalog, the memory,
  the tracing and the evaluation code.
