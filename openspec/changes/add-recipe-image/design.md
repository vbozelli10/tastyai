# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **A turn is a fixed graph:** understand, then respond, search, present or
  compare, then localize (translate a reply code wrote). The `present` step
  reads the chosen recipe with the `get_recipe` tool and writes it out in
  full.
- **The catalog record of a recipe is English** and holds a title, a
  one-sentence description written by a template, ingredient lines,
  ingredient names without quantities, directions, a cuisine and a meal
  type.
- **Measured on the catalog (30,000 recipes):**

  | | Median | 99% are under | Longest |
  |---|---:|---:|---:|
  | Title, characters | 23 | 64 | 170 |
  | Ingredient names per recipe | 9 | 23 | 50 |
  | One ingredient name, characters | 9 | 25 | 114 |

  - Every recipe has at least one ingredient name.
  - 1,051 ingredient names of 290,839 hold something that is not a letter, a
    space, a hyphen or an apostrophe ("1 (8 oz.) pkg. cream cheese"). 34 are
    longer than 40 characters.
  - The template description ends with the time ("ready in about 13
    minutes"). A number in a picture's description tends to show up as text
    in the picture.
  - The cuisine is right about 84% of the time and the meal type about 72%.
    The catalog marks a cuisine as "scored" (detected) or "default"
    (assumed).
- **OpenRouter has an image API of its own:** `POST /api/v1/images`, with a
  model, a text description and size settings. It is not the chat API the
  agents use, and the chat client cannot call it. It answers with the
  picture as base64 text, the format, and the cost of the request.
  - Billing is all or nothing: a request that fails is not billed.
  - No credit gives status 402, a spending limit on the key gives 403, a
    generation that did not finish gives 502.
- **Prices on 2026-12-17,** read from OpenRouter's list of image models:

  | Model | Price of one image | Settings it accepts |
  |---|---:|---|
  | `recraft/recraft-v4.1-flash` | $0.007 | Shape only. No size, no format |
  | `black-forest-labs/flux-3-image-klein` | $0.008 at size 768, $0.009 at 1K | Size, shape, PNG or JPEG |
  | `black-forest-labs/flux.2-klein-4b` | $0.014 | Size, shape |
  | `krea/krea-2-medium-turbo` | $0.015 | Size, shape |
  | `bytedance-seed/seedream-5-0-flash` | $0.018 | Size from 1K, shape, format |
  | Google Gemini image models | Per output token ($30 per million) | Size, shape |
  | `openai/gpt-image-2` | $0.13 for the example in the documentation | Shape, quality |

- **What a turn costs today** (measured with the default model): presenting
  a chosen recipe $0.0005, a search turn $0.0016, the demo conversation in
  Spanish $0.0056. One image at $0.008 costs more than that whole
  conversation.
- **`httpx` is installed already,** as a dependency of the OpenRouter chat
  client. Pillow is not installed.

## Goals / Non-Goals

**Goals:**
- One image of the dish for each recipe chosen, as the `recipe-image` and
  `conversation-orchestrator` specs now require.
- A cost that is known in advance: one image per chosen recipe, never the
  same image twice.
- A conversation that goes on when the image service fails or is slow.
- A description of the picture that is the same for the same recipe, and
  that code can test.

**Non-Goals:**
- An agent or a tool for images. See D1.
- A model call that writes the description of the picture.
- Images for suggestions, or on request for a recipe that was not chosen.
- Judging by code whether the picture shows the dish.
- Editing an image, or a second version of it.
- A limit on the number of images in a session.
- Showing the image inside a chat window.

## Decisions

### D1. A function the orchestrator calls, not an agent and not an MCP tool
Generating the image is one function: it takes a catalog record and returns a
result that names a file. The orchestrator calls it in a step of its own
after a chosen recipe was presented.
- **Why not an agent:** an agent is worth its cost when there is something
  to decide or to try again in another way. Here nothing is decided. The
  moment is fixed (a recipe was chosen), the input is fixed (its record) and
  the work is one request. A model in the middle could only skip the image,
  or ask for images nobody chose, at 16 times the cost of the turn.
- **Why not a tool the model may call:** the same reason. The assignment
  says "for each final recipe choice". Code can keep "each"; a model that
  chooses when to call a tool cannot.
- **Why not on the recipes MCP server:** that server offers the catalog to
  agents, which pick tools and arguments. It runs with no API key and makes
  no request to the internet. An image tool would give it a key, a network
  dependency and a cost, for a caller that is not an agent.
- **Why not an MCP server of its own:** a protocol between two parts earns
  its place when several clients use the same tools, or when the client is a
  model that picks them. Here one piece of code calls one function. A server
  would add a process to start and stop and a way to fail, and nothing else.
  If a second client needed images later, this function could be put behind
  a server without changing it.
- **What is kept from the other parts:** the orchestrator still owns the
  conversation, and the image step changes nothing in its state except what
  the turn reports.

### D2. One more step in the turn, at the same time as the translation
The turn graph gains a step, `illustrate`. It runs after `present`, and only
when `present` wrote out a recipe.
- `present` passes the record it read to the next steps, so the record is
  not read a second time.
- `illustrate` and `localize` start together and the turn ends when both are
  done. In Spanish a full recipe takes 2 to 4 seconds to translate; the turn
  then takes the longer of the two, not the sum.
- The step writes one value, the image result. It never writes the reply,
  the messages or the recipe chosen.
- When the conversation was started without an image function, the step
  does nothing and the turn reports that no image was asked for.
- **Why a step of the graph:** tracing will show it as one node with its
  time and cost, next to the model calls.
- **Alternatives rejected:**
  - Inside `present`. The recipe would wait for the picture before it can be
    translated, and one node would do two unrelated things.
  - After the turn, started by the terminal command. Each interface would
    have to remember to do it, and the turn would no longer report its own
    cost.
  - Sending the recipe first and the picture later. It needs a turn that
    answers in two parts, which belongs to a chat interface.

### D3. Code writes the description of the picture
The description is a fixed text with three values from the record:

```
Appetizing photo of the finished dish "<title>", <cuisine> cuisine.
Main ingredients: <names>.
The dish is served and ready to eat, on a plain table, in natural light,
seen from a three-quarter angle.
No text, no letters, no numbers, no logos, no people, no hands.
```

- The part about the cuisine is left out when the catalog only assumed it.
- The template description of the catalog is not used: it repeats the
  ingredients and ends with a number of minutes.
- The meal type is not used: it is wrong for about 3 recipes in 10, and the
  title says what the dish is.
- **Why code and not a model:**
  - It is free, and the image is already the most expensive call.
  - The same recipe gives the same text, so the stored image can be found
    again (D7) and a test can compare the text.
  - A model would describe a dish it has never seen from the same title and
    ingredients, and could add things the recipe does not have.
- **Alternative rejected:** one model call that writes a richer description
  (the plate, the garnish, the light). It may give a better picture. It
  costs a call, changes from run to run, and can only be judged by eye. It
  can be added later behind the same function if the pictures are poor.

### D4. What goes from the record into the description
- **The title,** with quotation marks and line breaks removed, cut at 80
  characters.
- **The first 8 different ingredient names,** in the order of the recipe.
  The first ones are usually the main ones.
  - A name is left out when it is longer than 40 characters or holds
    anything but letters, spaces, hyphens and apostrophes.
- **The cuisine,** when it was detected.
- **Never the directions or the ingredient lines.** They are the long, free
  text of the record, and the place where a stranger's instruction would be.
- **Why so strict:** the worst a hostile recipe can do here is a wrong
  picture or text in it, which is a small harm. The limits cost nothing, and
  they also keep the description short and the same shape for every recipe.

### D5. OpenRouter's image API, called directly
One request: `POST https://openrouter.ai/api/v1/images` with the model, the
description, one picture, the size, the shape and the format PNG. The answer
is read as base64 text; the request says so (`response_format: "b64_json"`),
although it is also what the service does when nothing is said.
- The request is made with `httpx`, which is declared as a dependency.
- The API key is the one the agents use, read the same way.
- **Why base64 and not a download link:** the link is a second request to
  another host, which can fail on its own, and it expires after 24 hours.
- **What is sent:** the description of D3 and nothing else. No message of
  the person, no preference, no session id.
- **Alternative rejected:** an image model behind the chat API (the Gemini
  image models). It would reuse the chat client, but those models are priced
  per token, so the price of one picture is not known in advance, and the
  cheapest models are only on the image API.

### D6. The model and the size
| Setting | Value |
|---|---|
| Model | `black-forest-labs/flux-3-image-klein` |
| Size | `768`, the smallest the model offers |
| Shape | 4:3, wider than tall |
| Format | PNG |
| Pictures per request | 1 |

- **Why this model:** it is the cheapest that accepts a size and a format,
  so the price ($0.008) and the file type are known before the request.
  Recraft Flash is $0.001 cheaper and accepts neither.
- **Why the smallest size:** the picture goes with a recipe in a
  conversation. It does not need to be printed.
- **Why 4:3:** a plate seen from above the table fits a picture that is a
  little wider than tall.
- The model can be changed with `TASTYAI_IMAGE_MODEL`. The size, shape and
  format are constants: a model that does not accept them needs a code
  change, and the README says so.
- **Confirmed by the live requests (2026-12-17):** the size `768` at 4:3
  gives 880 x 672 pixels, so the shorter side is above the 512 of D8 and the
  size stays `768`. One image took 6.3 to 7.6 seconds in seven requests of
  eight and 34 seconds in one, and cost $0.008, as listed. See "Measured"
  below.

### D7. One image per recipe, found again by its name
The file is `data/images/<recipe id>-<key>.png`. The key is the first 10
characters of a SHA-256 hash of the model, the size, the shape and the
description.
- Before any request, the function looks for that file. If it is there and
  passes the check of D8, it is the result, and no request is made.
- A change of model, size or description gives another key, so another
  file. The old file stays and is not used.
- The file is written under a temporary name and then renamed, so a request
  that is interrupted never leaves half a file under the final name.
- `data/images/` is ignored by git.
- **Why the key:** without it, a better description or another model would
  keep showing the old picture.
- **Alternative rejected:** keeping the images in the conversation state.
  They would be lost at the end of the session, and the same recipe chosen
  tomorrow would be paid for again.

### D8. The check on what comes back
Before the bytes are stored, and before a stored file is reused, code checks:

- The file starts with the PNG signature and ends with the PNG end marker.
- The width and height in its header give a shorter side of at least 512
  pixels.

Anything else is a failure: an answer with no picture, bytes in another
format, a picture that is too small.
- **Why read the header by hand:** it is 24 bytes at a fixed place. Pillow
  would be a new dependency for two numbers.
- **What the check cannot see:** what the picture shows. A grey rectangle of
  the right size passes. See Risks.

### D9. Failures, the second try and the time limit
The function never raises. It returns a result with a reason.

| What happened | Second try | Reason reported |
|---|---|---|
| Network error, connection refused | Yes | `network` |
| Status 500 to 599 (502: the generation did not finish) | Yes | `provider` |
| Status 408 or 429 | Yes | `provider` |
| Status 402 | No | `no_credit` |
| Status 403 | No | `key_limit` |
| Any other status 400 to 499 (a refused or invalid request) | No | `refused` |
| An answer that fails the check of D8 | No | `invalid_image` |
| The time is up | No | `timeout` |
| Anything else that goes wrong in the function (a bug, a full disk) | No | `error` |

- All the work for one image has 60 seconds. A second try starts only while
  time is left, and gets what is left.
- **Why no second try after an answer that fails the check:** that request
  was billed. Asking again would pay twice for a model that just showed it
  does not return what was asked.
- **Why 60 seconds:** the documentation shows images that take from 2 to 94
  seconds depending on the model. A person waiting for a recipe should get
  it within a minute, with or without the picture.

### D10. Cost limits and what a turn reports
- At most 2 requests for one image, and one image per turn. The count is
  kept apart from the model calls and the translation calls, like those are
  kept apart from each other.
- The image result holds: `generated`, `reused` or `failed`; the file; the
  model; width and height; the number of requests; the seconds; the cost in
  US dollars as OpenRouter reports it, or nothing when it reports none; the
  reason of a failure, and the short message of the service when it gave
  one.
- The turn result gains this value. It is empty when no image was asked
  for.
- Each request is logged on one line, like the model calls: the model, the
  cost, the seconds and the outcome.
- **Why the cost comes from the answer and not from a price table:** the
  price depends on the model and the size, and changes. The answer says what
  was billed.

### D11. The image in every language
- The description is English, because the record is.
- The picture has no text, so nothing in it needs translating.
- The same recipe has the same key in every conversation, so an image made
  in an English conversation is reused in a Spanish one.

### D12. The terminal command
- While a request is being made, the command prints "Generating an image of
  the dish...". Nothing is printed for a reused image.
- After the recipe it prints one line: "Image of the dish: <path>", or "No
  image could be generated for this recipe."
- `--open-images` opens each image with the viewer of the system.
- `--no-images` starts the conversation without an image function.
- These lines stay in English, like the other lines the command prints
  itself (decided in `add-language-detection`).

### D13. Configuration
| Setting | Where | Value |
|---|---|---|
| Image model | `TASTYAI_IMAGE_MODEL`, optional | Default: D6 |
| API key | `OPENROUTER_API_KEY` | The one already in use |
| Size, shape, format | `settings.py` | D6 |
| Requests per image | `settings.py` | 2 |
| Time limit | `settings.py` | 60 seconds |
| Smallest shorter side | `settings.py` | 512 pixels |
| Title length, ingredient names | `settings.py` | 80 characters, 8 names of at most 40 |

### D14. Code layout
- `src/tastyai/agents/image.py`: the description, the key, the check, the
  request, the result record. It knows nothing about conversations.
- `orchestrator.py`: the step `illustrate`, and an optional image function
  given to the conversation, in the way the search function is given.
- `records.py`: the image result in the turn.
- `cli.py`: the two options and the lines of D12.
- `settings.py`: the constants of D13 and the path of the image folder.

### D15. Testing
- **The description, the key and the check** are pure functions, tested on
  records and bytes written in the tests. The tests build a real PNG of any
  size with the standard library.
- **The request** is tested with a stand-in for the image service
  (`httpx.MockTransport`): a picture, no picture, other bytes, a small
  picture, each failure of D9, the second try, the time limit, reuse.
- **The conversation** is tested with the scripted model and a stand-in for
  the image function, which records what it was asked for.
- **Two live tests** call the real image service, each into a temporary
  folder so that the request is really made:
  - one image of a demo recipe,
  - the demo conversation in English with its image.

  Every other live test runs without an image function. A full live run
  costs about $0.016 more.
- **Three images to look at:** the implementation generates the images of
  three recipes of the demo conversations into `data/images/`, and each one
  is looked at and described in the README. One of them is copied into the
  repository for the README.

### D16. One clarifying question, by code
This decision is not about images. The full live run of this change failed
one older test: to "I'm hungry" the model wrote "What kind of meal are you
in the mood for? Any cuisine, dish type, or dietary need I should know
about?". The spec asks for one question. The prompt already said "ONE short
question", and the same test had passed in five earlier live runs with the
same prompt: run alone four times on 2026-12-17 it failed twice.

- When the action is "ask", code keeps the reply up to its first question
  mark and drops the rest. A reply with one question mark, or none, is sent
  as the model wrote it.
- The prompt now also says that the reply ends with its only question mark,
  so that the model less often writes a second question that is then cut.
- Answers, declines and the closing question of a list of suggestions are
  not touched: the rule is for the clarifying question alone.
- **Why code and not only the prompt:** the prompt already had the rule and
  the model did not always follow it. A rule that must always hold is code,
  like every other rule of the conversation.
- **Why the first question and not the last:** the first is the one the
  model leads with; what follows is a list of examples ("Any cuisine, dish
  type ...?"). Cutting after the first leaves a whole reply.
- **Why here and not in a change of its own:** the fix is a few lines, and
  without it task 7.4 of this change cannot be checked. The proposal and the
  spec name it as a separate item.
- **Limitation:** a reply that opens with a short question of its own
  ("Hungry? What would you like to eat?") is cut after "Hungry?". Not seen
  in any live run.

## Risks / Trade-offs

- **The picture can be wrong and nothing notices.** A model can draw another
  dish, or add text in spite of the request. → Three images are looked at in
  this change. An automatic judge that reads images belongs to the
  evaluation suite.
- **A title alone can mislead the model.** "Mama Stella's Straciatella" is a
  soup; the name does not say so. → The ingredients are in the description.
  A richer description by a model is the next step if this is not enough
  (D3).
- **The image doubles the cost of a short conversation.** → One image per
  chosen recipe, reused for ever, and `--no-images` for runs that do not
  need pictures.
- **A session has no limit on images.** A person who chooses 20 different
  recipes costs $0.16. → Accepted: each one is a final choice the assignment
  asks an image for.
- **The turn that presents a recipe gets slower** by the time of one image.
  → Measured in the live runs: about 7 seconds, and 34 seconds once in eight
  requests. The translation runs at the same time, and the work stops at 60
  seconds. Sending the recipe first and the image after it would remove the
  wait; it needs a reply in two parts, which the terminal command and the
  turn result do not have yet.
- **The provider can refuse a description** because of a word in a title. →
  The turn reports it and the recipe is sent without a picture.
- **Old images stay on disk** when the model or the description changes. →
  Each file is about 1 MB, and the folder can be deleted at any time.
- **The picture can show an ingredient the recipe does not have.** The
  description names at most 8 ingredients and the model fills in the rest:
  the image of the Low Carb Italian Wedding Soup has slices of zucchini and
  mushrooms, which the recipe does not list. → Accepted: the assignment asks
  for a representative image. The reply itself, with the real ingredients,
  is written by code from the catalog.
- **The line about the image is English in a Spanish conversation.** → The
  same choice as for the other lines of the terminal command.
- **Another image model may reject the size or the format.** → The settings
  are named in one place and the README says which models were tried.

## Measured

Four live requests with the default model on 2026-12-17, each for one image:

| Recipe | Pixels | Seconds | Cost | File |
|---|---|---|---|---|
| Quick And Easy Chicken Parmesan (live test) | 880 x 672 | 6.3 | $0.008 | 1,022,374 bytes |
| Quick And Easy Chicken Parmesan | 880 x 672 | 7.0 | $0.008 | 1,045,890 bytes |
| Mama Stella's Straciatella | 880 x 672 | 7.4 | $0.008 | 1,007,856 bytes |
| Low Carb Italian Wedding Soup | 880 x 672 | 6.4 | $0.008 | 983,505 bytes |

Four more images were made by two full live runs (the image test and the
demo conversation, twice): 7.6, 7.1, 7.2 and 34.0 seconds, each 880 x 672
pixels and $0.008. Every one of the eight requests succeeded at the first
try. The cost is the one the service reported in its answer, not the listed
price.

The request that took 34 seconds had the same model and the same kind of
description as the others. The turn waited for it: the recipe is sent when
the image is ready or has failed, and never later than the 60 seconds of D9.

What each of the three images in `data/images/` shows (task 7.5), looked at
by hand:

| Recipe | What the picture shows | Text in it |
|---|---|---|
| Quick And Easy Chicken Parmesan (`rnlg-90942`) | A plate of spaghetti in tomato sauce with four browned chicken patties under melted cheese, grated Parmesan and parsley; a fork and a napkin beside it | None |
| Mama Stella's Straciatella (`rnlg-1941091`) | A bowl of clear broth with ribbons of cooked egg, shavings of Parmesan and parsley; a spoon beside it. A soup, although the title does not say so | None |
| Low Carb Italian Wedding Soup (`rnlg-1132234`) | A bowl of broth with meatballs and greens; a spoon beside it. It also has slices of zucchini and mushrooms, which the recipe does not list | None |

No picture has a person or a hand. The second request for the image of the
Straciatella reported "reused", no request and no cost (task 7.6).

## Open Questions

Both questions of this change are answered (see "Measured"):

- The pixels and the seconds of one image with the default model: 880 x 672
  pixels; 6.3 to 7.6 seconds in seven requests, 34 seconds in one.
- Whether the pictures of the default model show the dishes: the three
  images do, so no other model was tried. One of them adds two ingredients
  the recipe does not have, which is listed under Risks.

Still open, for the evaluation suite: a check by a model that reads images,
so that a wrong picture is noticed without a person looking at it.
