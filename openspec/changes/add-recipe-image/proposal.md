# Proposal

## Why

When the person chooses a recipe, the assistant presents it in full: title,
time, servings, nutrition, ingredients and directions. It shows no picture.
The assignment asks for one: "for each final recipe choice, the system should
generate a representative image of the dish", which "does not need to be
photorealistic but should visually align with the recipe's description".

The dataset has no pictures, so the image has to be generated.

Two things make this different from everything built so far:

- **It costs more than any other call.** One image costs about $0.008 with
  the cheapest suitable model on OpenRouter. Presenting the recipe costs
  about $0.0005. An image for every suggestion would multiply the cost of a
  conversation, so the image is made for the final choice only, and never
  twice for the same recipe.
- **Code cannot tell whether a picture shows the dish.** It can check that a
  picture came back, in the right format and size. Whether it looks like the
  recipe needs eyes, or a model as judge, which belongs to the evaluation
  suite.

## What Changes

- Generate one image of the dish when the person chooses a recipe:
  - only for the recipe chosen, never for suggestions, comparisons or
    answers,
  - through OpenRouter's image API, with the API key already in use,
  - saved as a file under `data/images/`.
- Build the description of the picture in code, from the catalog record of
  the recipe: its title, its ingredient names and its cuisine. No model call
  writes it.
  - The same recipe always gives the same description.
  - Only short fields of the record are used, cleaned and cut to a fixed
    length: recipe text was written by strangers on the internet.
  - The description asks for a picture with no text in it, so the image is
    the same in every conversation language.
- Generate an image once per recipe. Choosing the same recipe again, in the
  same session or a later one, reuses the stored file and costs nothing.
- Never let the image break the conversation:
  - The full recipe is always sent, with or without an image.
  - A failed request is tried once more when that can help (a network error,
    a provider error) and not when it cannot (no credit, a refused request).
  - All the work for one image has a time limit.
- Check what comes back before calling it an image: a PNG file of at least
  the expected size.
- Report, for each turn, whether an image was generated, reused or could not
  be made, where it is, and what it cost and how long it took. Tracing and
  the evaluation suite will use this later.
- Show the image in the terminal conversation: the command prints where the
  file is, can open it, and can run with images switched off.
- Send one clarifying question, never two. This is not about images: the
  live run of this change found it. To "I'm hungry" the model sometimes
  writes two questions where the spec asks for one. Code now keeps the
  first.

Out of scope for this change:

- An image for every suggestion, or on request for a recipe that was not
  chosen ("show me a picture of the first one").
- Judging whether the picture looks like the dish. A live check produces
  three images for a person to look at; an automatic judge belongs to the
  evaluation suite.
- A model call that writes a richer description of the picture.
- Editing an image or generating a second version ("make it brighter").
- Showing the image inside a chat window. The terminal prints a file path.
- Memory across sessions, tracing and the evaluation suite.

## Capabilities

### New Capabilities
- `recipe-image`: generating an image of a recipe from its catalog record.
  What the picture is described from, what is accepted as an image, when a
  stored image is reused, what happens when the service fails, what one
  image may cost and what is reported about it.

### Modified Capabilities
- `conversation-orchestrator`: gains requirements for generating an image
  for each recipe chosen, presenting the recipe whether or not the image was
  made, running without images, and reporting the image of each turn. Four
  existing requirements change:
  - "A turn has a known maximum cost": image requests are counted,
    separately, and are made only in a turn where a recipe is chosen.
  - "Conversation in the terminal": the command shows where the image is,
    says when there is none, and can run without images.
  - "Handles the demo conversation": the chosen recipe comes with an image.
  - "Decides what each message needs": a clarifying question holds one
    question, whatever the model writes.

`recipe-agent`, `recipes-mcp`, `recipe-search` and `recipe-catalog` do not
change. The image is not a tool of the recipes MCP server and the search
agent never asks for one.

## Impact

- New code: one module that builds the description, calls the image API,
  checks the result and stores the file.
- Changed code: the orchestrator (one new step after a chosen recipe is
  presented), its records, the settings and the terminal command.
- New dependency: `httpx`, declared in `pyproject.toml`. It is already
  installed, because the OpenRouter client uses it. The image API is not a
  chat API, so the chat client cannot call it.
- New setting: `TASTYAI_IMAGE_MODEL`, optional. Without it the default image
  model is used.
- New folder: `data/images/`, ignored by git.
- Cost, with the default model (`black-forest-labs/flux-3-image-klein` at
  its smallest size, priced by OpenRouter on 2026-12-17):
  - $0.008 for each recipe chosen for the first time. Nothing when the image
    is reused.
  - No change for any other turn.
  - A request that fails is not billed.
  - The demo conversation in Spanish goes from about $0.0056 to about
    $0.0136: the image becomes the largest single cost in it.
- What leaves the machine: the title and ingredient names of the recipe.
  Nothing the person wrote is sent to the image service.
- Tests: tests with a stand-in for the image service, which cost nothing;
  two live tests that generate one image each (about $0.016 for both).
- Later changes:
  - Tracing can show the image request as one step of the turn, with its
    cost and time.
  - The evaluation suite can ask a model that reads images whether the
    picture shows the dish.
  - A chat interface can show the file inline.
