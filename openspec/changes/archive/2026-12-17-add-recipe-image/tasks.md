# Tasks

## 1. Setup (D5, D6, D13, D14) — spec: recipe-image

- [x] 1.1 Add the image constants to `settings.py` (variable name `TASTYAI_IMAGE_MODEL`, default model `black-forest-labs/flux-3-image-klein`, size `768`, shape `4:3`, format PNG, 2 requests per image, 60 seconds, shorter side 512 pixels, title 80 characters, 8 ingredient names of at most 40 characters, the image API address) and verify a unit test reads each value
- [x] 1.2 Add the image folder `data/images/` to the paths in `settings.py` and to `.gitignore`, and verify a unit test gets the path and `git check-ignore data/images/x.png` names the rule
- [x] 1.3 Declare `httpx` in `pyproject.toml` and verify `pip install -e .` succeeds and `python -c "import httpx"` runs
- [x] 1.4 Create `src/tastyai/agents/image.py` and verify `python -c "import tastyai.agents.image"` succeeds
- [x] 1.5 Read the image model from `TASTYAI_IMAGE_MODEL`, with the default when it is empty or not set, and verify the "Image model not set" and "Image model set" scenarios pass
- [x] 1.6 Add `TASTYAI_IMAGE_MODEL` to `.env.example` and to the settings table of the README, and verify both name the variable and its default

## 2. The description of the picture (D3, D4) — spec: recipe-image

- [x] 2.1 Write the description from a catalog record (title, ingredient names, cuisine) and verify the "Title and ingredients" scenario passes on the record of "Quick And Easy Chicken Parmesan"
- [x] 2.2 Verify the "The same record twice" scenario passes, and that two different recipes give two different descriptions
- [x] 2.3 Leave the cuisine out when the catalog only assumed it, and verify the "A cuisine the catalog only assumed" scenario passes and a detected cuisine is named
- [x] 2.4 Take the first 8 different ingredient names in the order of the recipe, and verify the "A recipe with many ingredients" scenario passes with a record of 15 names that repeats "salt" and "pepper"
- [x] 2.5 Leave out a name that is longer than 40 characters or holds anything but letters, spaces, hyphens and apostrophes, and verify the "An ingredient name that is not a name" scenario passes and "Parmesan cheese" and "half-and-half" are kept
- [x] 2.6 Remove quotation marks and line breaks from the title and cut it at 80 characters, and verify the "A very long title" scenario passes with a title of 170 characters
- [x] 2.7 Verify the "Directions are left out" scenario passes, and that no ingredient line with a quantity is in the description
- [x] 2.8 Verify the "No text asked for" scenario passes for three different records
- [x] 2.9 Verify on the real catalog (marked `full_data`) that a description can be written for every one of the 30,000 recipes, that none is longer than 700 characters and that each names at least one ingredient

## 3. The stored file and the check (D7, D8) — spec: recipe-image

- [x] 3.1 Write a test helper that builds a real PNG of a given width and height with the standard library, and verify a unit test reads its signature and its size back
- [x] 3.2 Read the width and height of a PNG from its header and check its signature and its end marker, and verify unit tests for a good file, an empty file, a JPEG, a text file and a PNG cut in the middle
- [x] 3.3 Reject a picture whose shorter side is under 512 pixels and verify the "A picture that is too small" scenario passes on bytes, and that 768 by 576 passes
- [x] 3.4 Work out the file name from the recipe id, the model, the size, the shape and the description, and verify a unit test gets the same name twice and another name when the model or the description changes
- [x] 3.5 Write the file under a temporary name and rename it, and verify a unit test finds the final file and no temporary file left in the folder
- [x] 3.6 Create the image folder when it does not exist, and verify a unit test stores an image in a folder that was not there

## 4. The request (D5, D9, D10) — spec: recipe-image

- [x] 4.1 Write the result record (generated, reused or failed; file; model; width and height; requests; seconds; cost; reason) and verify a unit test builds one of each kind
- [x] 4.2 Send one request to the image API with the model, the description, one picture, the size, the shape and the format, read the picture from the answer and store it, and verify with a stand-in for the image service that the "An image for a recipe" and "One image per request" scenarios pass
- [x] 4.3 Verify with the stand-in that the request holds the API key in its header, and that neither the key nor the picture's bytes appear in the log
- [x] 4.4 Verify the "No model call" scenario passes: an image is generated with no language model given to the function
- [x] 4.5 Return the stored file without a request when it exists and passes the check, and verify the "The same recipe again" and "Another image model" scenarios pass
- [x] 4.6 Generate again when the stored file fails the check, and verify the "A stored file that is not an image" scenario passes with an empty file and with a file cut in the middle
- [x] 4.7 Treat an answer without a picture, or with bytes that fail the check, as a failure with no file stored and no second request, and verify the "An answer with no picture" and "Bytes that are not an image" scenarios pass
- [x] 4.8 Try once more after a network error, a status from 500 to 599, 408 or 429, and verify the "A network error, then a picture" and "The provider fails twice" scenarios pass
- [x] 4.9 Do not try again after status 402, 403 or another status from 400 to 499, and verify the "No credit" and "A refused request" scenarios pass, and that status 403 reports the spending limit as its reason
- [x] 4.10 Stop all the work for one image at the time limit, and verify the "A service that does not answer" scenario passes with a stand-in that never answers and a time limit of one second in the test
- [x] 4.11 Verify the "Counting requests" scenario passes for each failure of 4.7 to 4.10: never more than 2 requests
- [x] 4.12 Never raise to the caller, and verify a unit test gets a failed result when the stand-in raises an error the code does not know, and when the answer is not JSON
- [x] 4.13 Read the cost from the answer and measure the seconds, and verify the "A generated image", "A reused image" and "The service reports no cost" scenarios pass
- [x] 4.14 Log each request on one line (model, outcome, cost, seconds) and verify a unit test finds the line for a generated image and for a failed one

## 5. The step in the conversation (D1, D2, D10, D11) — spec: conversation-orchestrator

- [x] 5.1 Add the image result to the turn result and to the values of one turn, empty at the start of each turn, and verify the "A turn with no image" scenario passes
- [x] 5.2 Give the conversation an optional image function and pass the record that `present` read to the next step, and verify every existing test still passes without an image function
- [x] 5.3 Add the step `illustrate` after `present`, started together with `localize`, and verify with the scripted model and a stand-in for the image function that the "Choosing a recipe" scenario passes and the function received the record of the chosen recipe
- [x] 5.4 Verify the "Suggestions" and "A comparison" scenarios pass, and that a greeting and a clarifying question ask for no image
- [x] 5.5 Verify the "The chosen recipe cannot be presented" scenario passes
- [x] 5.6 Verify the "Choosing another recipe later" scenario passes: two turns, one request for an image in each, for two different recipes
- [x] 5.7 Verify the "The image cannot be generated" scenario passes: the reply, the recipe chosen and the rest of the state are the same as in a turn whose image was generated
- [x] 5.8 Verify the "The image service does not answer" scenario passes with a stand-in that reports a timeout
- [x] 5.9 Verify the "Choosing in Spanish" scenario passes: the reply is translated and the image function receives the same record as in English
- [x] 5.10 Verify the "The same recipe in two languages" scenario passes with the real image function and a stand-in for the image service: two conversations, one request
- [x] 5.11 Verify the "A turn with a new image", "A turn with a reused image" and "A turn with a failed image" scenarios pass
- [x] 5.12 Verify the "Images switched off" scenario passes
- [x] 5.13 Verify the "A turn where a recipe is chosen" and "A turn where no recipe is chosen" scenarios pass, and that a turn with an image still counts no more than 3 model calls and 2 translation calls
- [x] 5.14 Verify with a slow stand-in for the image function that the translation of the reply does not wait for the image: both steps start before either ends

## 6. The terminal command (D12) — spec: conversation-orchestrator

- [x] 6.1 Build the image function from the API key, the image model and the image folder at start-up, and give it to the conversation
- [x] 6.2 Print one line with the path after the recipe, and verify the "The image of a chosen recipe" scenario passes with the scripted model and a stand-in for the image service
- [x] 6.3 Print a line saying that no image could be generated, and verify the "No image" scenario passes
- [x] 6.4 Print "Generating an image of the dish..." while a request is made and nothing for a reused image, and verify both in one test that chooses the same recipe twice
- [x] 6.5 Add `--no-images` and verify the "Run without images" scenario passes
- [x] 6.6 Add `--open-images` and verify the "Opening the image" scenario passes with a stand-in for the viewer, and that nothing is opened without the option or when no image was made
- [x] 6.7 Verify the "Starting and ending" scenario still passes: the recipes MCP server is stopped after a conversation with an image

## 7. Live checks (D6, D15) — specs: recipe-image, conversation-orchestrator

- [x] 7.1 Add a live test that generates one image of a demo recipe into a temporary folder, and verify the "An image of a demo recipe" scenario passes with `pytest --live -m live`
- [x] 7.2 Print in that test the width, the height, the seconds, the cost and the size of the file, and verify each figure is in the test output; if the shorter side is under 512 pixels, change the size to `1K` and record it in the design
- [x] 7.3 Give the live demo conversation in English the real image function, into a temporary folder, and verify the "An image of the chosen recipe" scenario passes
- [x] 7.4 Verify the other live tests still pass and that each of their turns reports that no image was asked for
  - First full live run on 2026-12-17: 17 passed, 1 failed (`test_request_too_vague_to_search_live`: the model wrote two questions where the spec asks for one; nothing to do with images). Fixed in group 9. Second full live run, after the fix: 18 passed.
- [x] 7.5 Generate the images of three recipes of the demo conversations into `data/images/`, look at each one, and verify each shows the dish named in its title and holds no text; record in the design what each shows, and try the next model of D6 if one does not
- [x] 7.6 Generate one of them a second time and verify the result reports "reused", no request and no cost

## 8. Documentation and final checks

- [x] 8.1 Add a "Recipe image" section to the README (when an image is made, what the picture is described from, what is checked, what it costs, the numbers of 7.2 and one of the three images) and verify it names the limitations listed under Risks in the design
- [x] 8.2 Add the rules this change enforces to the table "What the model decides and what code guarantees" in the README, and the two options to the part about starting a conversation
- [x] 8.3 Run the full suite without live tests and verify it passes, the tests that existed before this change included
- [x] 8.4 Update the status table, the test counts and the project layout in the README and verify they match the repository
- [x] 8.5 Run `openspec validate add-recipe-image --strict` and verify it passes

## 9. One clarifying question (D16, found by the live run of 7.4) — spec: conversation-orchestrator

- [x] 9.1 Keep a clarifying question up to its first question mark in code, and verify the "The model writes two questions" and "Two questions in Spanish" scenarios pass with the scripted model
- [x] 9.2 Verify a clarifying question with one question mark or none is sent as the model wrote it, and that an answer or a decline with two questions is not cut
- [x] 9.3 Tell the model in the prompt that the reply ends with its only question mark, and verify the "Request too vague to search" scenario still passes with the scripted model
- [x] 9.4 Run the two live tests of a clarifying question (English and Spanish) three times each, print each reply, and verify every run passes
- [x] 9.5 Run all live tests again, verify they pass, and tick 7.4
- [x] 9.6 Add the rule to the table "What the model decides and what code guarantees" in the README, run the full suite without live tests and `openspec validate add-recipe-image --strict`, and verify both pass
