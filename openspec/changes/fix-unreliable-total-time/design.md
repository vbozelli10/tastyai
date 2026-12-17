# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach,
all measured on the current catalog of 30,000 recipes:

- **How time is estimated today:** the durations read from the directions are
  added up, then a preparation estimate is added (5 minutes plus 1 per
  ingredient, at most 30). A recipe with no duration read gets the
  preparation estimate alone, between 6 and 30 minutes.
- **6,982 recipes (23%) have no duration read.** Their median time is 13
  minutes. The median of the others is 49 minutes.
- **They are of two kinds.** 2,373 only mix and serve (dips, dressings,
  drinks): the preparation estimate is right for them. 4,609 bake, simmer,
  chill or marinate without saying how long: the estimate is wrong for them.
- **Some durations are written but not read:** "an hour", "1 full hour",
  "15 more minutes", "l0 hours", "11/2 hours", "15/20 minutes", "30 seconds".
- **Nutrition already has an "unknown" marker.** A recipe has
  `nutrition_known` and four values that are empty when it is false. Search
  never lets such a recipe pass a nutrition limit. The search agent's checks
  and the replies already handle it.
- **No LLM in the pipeline.** That was decided in the first change and holds
  here.
- **The description is part of the text that is embedded.** It ends with
  "ready in about N minutes", so a changed time changes the vector.

## Goals / Non-Goals

**Goals:**
- A time limit that can be trusted: every recipe that passes it has a time
  that was read from its directions, or has nothing to cook.
- No number shown for a time the catalog does not know.
- The same rules for unknown time as for unknown nutrition, so there is one
  pattern to learn.
- The same catalog on every run, at no cost.

**Non-Goals:**
- A correct time for every recipe. A recipe that states some durations but
  not all still gets a total that is too low (see D4).
- Fixing nutrition for ingredient lines without a quantity.
- Separate preparation and cooking times.
- Estimating a missing time from the dish ("a lasagna takes about an hour").

## Decisions

### D1. Unknown is a marker, not a number
A recipe gets `time_known` (true or false) and `total_minutes`, which is empty
when `time_known` is false. This is the pattern nutrition already uses.

Alternatives considered:
- *Keep the preparation estimate and add only the flag:* every place that
  shows or filters time would have to remember the flag. One that forgets
  shows the 13-minute lasagna again. Rejected: an empty value cannot be shown
  by mistake.
- *Remove these recipes from the catalog:* about 15% of the recipes, and most
  are good answers to a search that sets no time limit. Rejected.
- *Ask a model how long each recipe takes:* about 4,300 model calls on every
  pipeline run, a different answer on each run, and against the decision to
  use no LLM in the pipeline. Rejected.

### D2. When the time is unknown
The time is unknown in three cases:

1. **No duration was read, and the directions cook or wait.** They contain a
   word from the list in D5 (bake, simmer, chill, marinate...).
2. **A duration has no amount:** "several hours", "a few hours", "a couple of
   hours". The number read from the other steps would be far too low.

3. **A main dish whose directions cook nothing.** The recipe is labeled as a
   dinner, no duration was read and no word from the list appears. Such
   directions are almost always incomplete in the dataset: a note ("You will
   also need 1 cooking bag"), a link to another site, or the first step only
   ("Beat 2 eggs and mix into cottage cheese. Set aside.").

Any other recipe with no duration and no such word keeps the preparation
estimate: a dip, a dressing, a salad or a drink has nothing to wait for.

The third case was added after the first rebuild. The live demo then suggested
"Italian Chicken - 9 min" as the first quicker option, and its directions are
that note about a cooking bag. Of the 62 low-carb Italian dinners that kept
the preparation estimate, about 50 had incomplete directions and about 10 were
real no-cook dishes (sandwiches, a salad). Those 10 lose their time too. That
is the safe side: they are still found by a search without a time limit.

Measured after the first rebuild, with the first two cases: 78.2% of the
recipes have a time read from the directions, 7.8% have the preparation
estimate only, and 14.0% are unknown (3,825 for the first reason, 369 for the
second). After the second rebuild, with the third case and the cookware
words of D5: 84.9% known and 15.1% unknown (4,006 for the first reason, 369
for the second, 149 for the third).

Alternative considered for the third case: *look for raw meat or pasta in the
ingredients.* "Chicken" is raw in one recipe and cooked in the next, and ham,
tuna and salami need no cooking. Rejected: the meal type is a simpler signal,
and the wrong answer it gives is "unknown", not a wrong number.

### D3. Read more of the durations that are written
Before a step is read, three typing problems are repaired: a letter in place
of a digit ("l0 hours", "3O minutes"), a mixed number that lost its space
("11/2 hours" is 1 1/2), and a range written with a slash ("15/20 minutes").

Then these forms count, in addition to the ones read today:

| Form | Example | Counts as |
|---|---|---|
| "a" or "an" | "an hour", "a minute" | 1 |
| Half | "half an hour", "a half hour" | 0.5 |
| A word before the unit | "15 more minutes", "1 full hour" | the number |
| Seconds | "30 seconds" | half a minute |
| An amount of minutes without a number | "a few minutes", "several minutes" | 5 minutes |
| Two words | "over night" | as "overnight", 8 hours |

A range still counts at its upper end, and a step that starts with
"Meanwhile" or "While" is still not added.

**Days are not read.** In a sample, "1 day ahead" and "keeps for 3 days" were
far more common than "refrigerate for 2 days". Reading days added 24 hours or
more to 617 recipes, mostly wrongly.

Measured: 2,927 recipes get a different sum, 2,909 of them a higher one. The
18 lower ones had "11/2 hours" read as 2 hours.

Alternative considered: *a date-and-time parsing library.* These are built for
dates, not for "bake 20 to 25 minutes or until golden", and would be a new
dependency for a dozen patterns. Rejected.

### D4. A stricter rule was measured and rejected
The rule: also mark the time unknown when one step bakes, roasts, simmers,
chills, freezes or marinates without a duration, even if other steps state
theirs. It would catch a recipe like "brown the beef 5 minutes; bake until
bubbly".

It matched 2,123 more recipes (7% of the catalog). In a sample of 28, most had
a correct time: "roast" was the cut of meat, the step was "refrigerate until
ready to use", or the duration was in a later step. Rejected: it would hide
correct times to catch a smaller number of wrong ones. The remaining error is
listed under Risks.

### D5. The words that mean cooking or waiting
The list lives in `keywords.py` with the other word lists:

- **Heat:** bake, roast, broil, simmer, boil, cook, fry, saute, grill,
  preheat, oven, microwave, steam, toast, melt, heat, scald, poach, braise,
  sear, smoke, barbecue, slow cooker, crock pot, pressure cooker, degrees.
- **Waiting:** chill, refrigerate, freeze, marinate, soak, let rise, let
  stand, let sit, let rest, let cool, let set, until set, until firm.
- **Cookware and cooking as a noun:** pan, skillet, saucepan, pot, casserole,
  wok, griddle, broiler, stove, cooking, baking, boiling, frying. Added with
  the third case of D2: "pour into a greased pan" is followed by baking or
  chilling, even when the directions stop there.

Two rules keep ingredients from counting as cooking:

- Verb forms only, not "cooked", "baked", "fried" or "chilled": "add the
  cooked chicken" is not a cooking step.
- "Brown" counts, except in "brown sugar", "brown rice", "brown bread",
  "brown gravy" and "brown mustard".

A wrong match makes a time unknown that could have been shown. That is the
safe side: the recipe is still found by a search without a time limit.

Alternative considered: *reuse the cooking-method list of the description.*
It holds "stir", "pan" and "pot", which appear in recipes that cook nothing.
Rejected.

### D6. A time limit returns only recipes with a known time
The search adds "time is known" to the filter whenever a maximum time is set,
as it does for nutrition. Without a time limit, recipes with unknown time are
returned as before, marked unknown.

Alternative considered: *return them at the end of the list.* The search
agent would have to decide what to do with them on every search, and the
answer is always the same. Rejected.

### D7. The description stops giving a time it does not know
A description ends with "ready in about N minutes". For unknown time that
part is left out. The description is embedded, so the index is rebuilt.

### D8. The tools report unknown time as they report unknown nutrition
The three records of the MCP server gain `time_known`, and `total_minutes`
may be empty. In a comparison, `fastest_id` is chosen among the recipes with
a known time and is empty when there is none.

This changes the tools' output schema. The only clients are the two agents of
this project, and they are updated in this change.

### D9. Code writes "time not stated"
The rule that code writes the facts stays. Where a reply gives a time, code
writes "time not stated" for unknown time:

- **Suggestions:** "2. Quick And Easy Lasagna - time not stated, 663.6 kcal..."
- **Full recipe:** "Total time: not stated in the recipe"
- **Comparison of time:** the recipe is listed with "time not stated" and
  left out of the result. With one known time left there is nothing to
  compare, so the reply gives that time and names no winner. With none, it
  says so.
- **The recipes shown, as the model sees them:** "time unknown", so the model
  has no number to repeat.

### D10. "Something quicker" when no time is known
The orchestrator's model sets the new time limit to 5 minutes less than the
fastest of the latest suggestions. A suggestion with unknown time is skipped
for this. When none of them has a known time, the limit is 30 minutes, the
value the catalog check already uses for "quick".

The search agent needs no new rule: its checks already treat a missing value
as "does not meet the limit" and never loosen a limit to fit it. This change
adds tests for that.

### D11. The catalog is rebuilt, and checked against the old one
The stages `enrich`, `select`, `index` and `report` run again (about 25
minutes). The selection does not use time, so the same 30,000 recipes are
expected. A copy of the old catalog is kept during the rebuild to check that,
and to count how many times changed.

### D12. Tests
- **Reading durations and marking unknown:** unit tests, one or more per
  scenario, on direction text.
- **Search, tools, agents:** on the small index, which gains hand-written
  recipes with unknown time, with the scripted model.
- **Full catalog (`full_data`):** the two recipes from the live run (the
  lasagna is unknown, the roast beef is 600 minutes or more), the share of
  unknown time, and a search with a time limit returning only known times.
- **Live:** the demo conversation checks that every quicker option has a
  known time.

## Risks / Trade-offs

- **A recipe that states some durations but not all is still too low.** "Brown
  the beef 5 minutes; bake until bubbly" gets 5 minutes plus preparation.
  About 9% of the recipes at 30 minutes or less have such a step.
  → Listed as a known limitation. D4 explains why the stricter rule was not
  taken.
- **Fewer recipes pass a time limit.** Low-carb Italian dinners at 30 minutes
  or less go from 1,168 to 749, and at 15 minutes or less from 414 to 80. → Still far above the 5 the demo needs, and they are the ones
  whose time can be trusted.
- **The third case of D2 depends on the meal type label,** which is right
  about 72% of the time. A main dish labeled as a side keeps its estimate.
  → The label decides only between "unknown" and a preparation estimate, for
  recipes with nothing to cook: under 1% of the catalog.
- **A good recipe with unknown time is never suggested to someone who set a
  time limit.** → Accepted: suggesting it would mean claiming a time the
  catalog does not have.
- **A word list misses a way of cooking.** A recipe that "nukes" something
  keeps its preparation estimate. → The list is one constant and easy to
  extend; the report shows the share for each reason.
- **Every time changes, so every measured number in the README changes.**
  → The README is updated in this change.

## Migration Plan

1. Change the rules and the records, with the tests on the fixture.
2. Copy the old catalog, then run `enrich`, `select`, `index` and `report`.
3. Compare the new catalog with the copy: same ids, how many times changed.
4. Run the full-data tests and the live tests.

To go back: check out the previous code and run the same four stages.

## Open Questions

None.
