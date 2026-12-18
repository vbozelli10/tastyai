# conversation-orchestrator Specification

## Purpose

Defines the orchestrator: the agent that owns the conversation state, decides
what each message needs, hands searches to the recipe search agent and writes
every reply the person sees.

## Requirements

### Requirement: Owns the conversation state
The orchestrator SHALL keep, for one session, the messages exchanged, the
preferences the person has stated, the recipes shown so far, the recipe
chosen and the conversation language. No other component SHALL keep
conversation state. Between sessions, only the values of the session memory
SHALL be kept for the person: the messages and the recipes shown SHALL end
with the session.

#### Scenario: Preference stated earlier still applies
- **WHEN** the person says they are vegetarian and, two messages later, asks for a quick lunch
- **THEN** the search that follows is restricted to vegetarian recipes

#### Scenario: New session
- **WHEN** a new session starts for a person with nothing remembered
- **THEN** it has no messages, preferences, shown recipes or chosen recipe
- **AND** its conversation language is English

#### Scenario: New session of a returning person
- **WHEN** a session with messages and three recipes shown has ended and the same person starts a new one
- **THEN** the new session has no messages and no shown recipes
- **AND** it holds the diet restrictions and the ingredients to avoid that are remembered

### Requirement: Understands stated preferences
The orchestrator SHALL read from the person's words a maximum total time, limits
on carbohydrates and calories, diet restrictions (low-carb, vegetarian,
dairy-free) and ingredients to avoid, and keep them as named values in the
conversation state. The description of what the person wants and the
ingredients to avoid SHALL be kept in English, whatever language the person
writes in.

#### Scenario: Several preferences in one message
- **WHEN** the person writes "something Italian and low-carb for tonight, I have 30 minutes"
- **THEN** the state holds the low-carb restriction and a maximum total time of 30 minutes
- **AND** the description of what they want mentions an Italian dinner

#### Scenario: Ingredient to avoid
- **WHEN** the person writes "no mushrooms, please"
- **THEN** the state lists mushrooms as an ingredient to avoid

#### Scenario: Several preferences in one message in Spanish
- **WHEN** the person writes "algo italiano y bajo en carbohidratos para esta noche, tengo 30 minutos"
- **THEN** the state holds the low-carb restriction and a maximum total time of 30 minutes
- **AND** the description of what they want mentions an Italian dinner, in English

#### Scenario: Ingredient to avoid in Spanish
- **WHEN** the person writes "sin champiñones, por favor"
- **THEN** the state lists "mushrooms" as an ingredient to avoid

### Requirement: Decides what each message needs
For each message the orchestrator SHALL choose one of five actions: answer
directly, ask one clarifying question, hand a search to the recipe search
agent, compare recipes already shown, or answer a message about what it
remembers of the person. A clarifying question SHALL hold one
question: when the model writes more, the reply SHALL end after the first.

#### Scenario: Greeting
- **WHEN** the person writes "hello"
- **THEN** the orchestrator answers without running a search

#### Scenario: Request too vague to search
- **WHEN** the person writes "I'm hungry" and has stated no preference
- **THEN** the orchestrator asks one question about what they would like
- **AND** it does not run a search

#### Scenario: Clear request
- **WHEN** the person writes "a vegetarian dinner in under 40 minutes"
- **THEN** the orchestrator hands a search to the recipe search agent

#### Scenario: Question about recipes already shown
- **WHEN** recipes have been shown and the person writes "which of these is the quickest?"
- **THEN** the orchestrator compares the recipes shown
- **AND** it does not run a search

#### Scenario: Asking for a different option
- **WHEN** recipes have been shown and the person writes "do you have an option with less carbs?"
- **THEN** the orchestrator hands a search to the recipe search agent
- **AND** it does not answer with a comparison

#### Scenario: The model writes two questions
- **WHEN** the person writes "I'm hungry" and the model's reply is "Sounds good! What kind of meal are you in the mood for? Any cuisine or dietary need?"
- **THEN** the reply is "Sounds good! What kind of meal are you in the mood for?"

#### Scenario: Two questions in Spanish
- **WHEN** the person writes "tengo hambre" and the model's reply is "¿Qué te gustaría comer? ¿Alguna cocina en particular?"
- **THEN** the reply is "¿Qué te gustaría comer?"

#### Scenario: Question about the memory
- **WHEN** the person writes "what do you remember about me?"
- **THEN** the orchestrator answers with what it remembers
- **AND** it does not run a search

#### Scenario: A request to forget
- **WHEN** the person writes "please forget my preferences"
- **THEN** the orchestrator deletes what it remembers of the person
- **AND** it does not run a search

#### Scenario: A preference is not a message about the memory
- **WHEN** the person writes "remember that I'm vegetarian, and find me a lunch"
- **THEN** the orchestrator hands a search to the recipe search agent
- **AND** the preferences hold the vegetarian restriction

### Requirement: Delegates with a brief
When it hands over a search, the orchestrator SHALL give the search agent a
brief that holds a description of what the person wants, every preference in
the state, the ids of the recipes already shown and the number of recipes
wanted. The number wanted SHALL be the number the person asked for in that
message, kept between 1 and 5, or 3 when the message asks for none. It SHALL
NOT pass the conversation.

#### Scenario: Brief carries the state
- **WHEN** the state holds the low-carb restriction, a maximum of 30 minutes and two recipes already shown
- **THEN** the brief holds the low-carb restriction, the 30-minute limit and those two recipe ids

#### Scenario: A number of recipes asked for
- **WHEN** the person writes "show me five quick breakfast ideas"
- **THEN** the brief wants 5 recipes

#### Scenario: A number asked for in another language
- **WHEN** the person writes "muéstrame cuatro cenas vegetarianas"
- **THEN** the brief wants 4 recipes

#### Scenario: No number asked for
- **WHEN** the person writes "a quick vegetarian dinner"
- **THEN** the brief wants 3 recipes

#### Scenario: More than five asked for
- **WHEN** the person writes "give me ten pasta recipes"
- **THEN** the brief wants 5 recipes

#### Scenario: The number is not kept for the next search
- **WHEN** the person asked for five breakfasts and then writes "something quicker?"
- **THEN** the next brief wants 3 recipes

### Requirement: Follow-ups refine the search
When the person adds or changes a condition, the orchestrator SHALL update the
preferences and search again with all of them. Earlier preferences SHALL stay
in force until the person changes them.

#### Scenario: Something quicker
- **WHEN** the person has been shown a recipe that takes 45 minutes and writes "I like it, but do you have something quicker?"
- **THEN** the next brief has a maximum total time below 45 minutes
- **AND** it still holds every earlier preference

#### Scenario: Fewer carbohydrates
- **WHEN** the person writes "do you have an option with less carbs?" after seeing suggestions
- **THEN** the next brief has a carbohydrate limit below the lowest value among the recipes shown

#### Scenario: Preference changed
- **WHEN** the person said 30 minutes earlier and now writes "actually, I have an hour"
- **THEN** the maximum total time in the state becomes 60 minutes

### Requirement: Presents the chosen recipe in full
When the person chooses one of the recipes shown, or one of the recipes they
chose in an earlier session, the orchestrator SHALL record
it as the recipe chosen and present it in full: title, total time, servings,
nutrition per serving, ingredients and step-by-step directions.

#### Scenario: Choosing by position
- **WHEN** the person writes "I'll take the second one"
- **THEN** the reply presents the second recipe shown, with its ingredients and directions
- **AND** the state records it as the recipe chosen

#### Scenario: Nutrition unknown
- **WHEN** the chosen recipe has no known nutrition
- **THEN** the reply says nutrition is not available for it and gives no nutrition values

#### Scenario: A recipe chosen in an earlier session
- **WHEN** the person asks for the recipe they chose in an earlier session
- **THEN** the reply presents that recipe, with its ingredients and directions
- **AND** the state records it as the recipe chosen

### Requirement: Recipe facts come from the tools
Every recipe title, time, serving count, nutrition value, ingredient and
direction in a reply SHALL equal the value the recipe tools returned. In a
conversation that is not in English, the ingredients and directions SHALL be
translations of those values, in the same order and with the same amounts.
The orchestrator SHALL NOT suggest a recipe the search agent did not return.

#### Scenario: Values in a suggestion
- **WHEN** a reply suggests a recipe
- **THEN** the total time shown equals the value in the catalog for that recipe

#### Scenario: Full recipe
- **WHEN** a reply in English presents the chosen recipe
- **THEN** its ingredients and directions are the ones in the catalog, in the same order

#### Scenario: Full recipe in another language
- **WHEN** a reply in Spanish presents a chosen recipe that has 5 ingredients and 9 directions
- **THEN** the reply lists 5 ingredients and 9 directions, in the order of the catalog
- **AND** the title equals the title in the catalog

### Requirement: Says plainly when limits were loosened or nothing fits
When the search agent loosened a limit, the reply SHALL say which limit and
what value was used. When nothing was found, the reply SHALL say so and suggest
a condition the person could relax.

#### Scenario: Time limit loosened
- **WHEN** the search agent reports that it loosened the time limit from 10 to 20 minutes
- **THEN** the reply says nothing was found within 10 minutes and that the suggestions take up to 20

#### Scenario: Nothing found
- **WHEN** the search agent returns "nothing found"
- **THEN** the reply says no recipe fits
- **AND** it suggests no recipe

### Requirement: Stays on the subject of food
The orchestrator SHALL decline requests that are not about food, cooking or
meals, politely and without running a search, and offer to help find a meal.

#### Scenario: Unrelated request
- **WHEN** the person writes "write me a cover letter"
- **THEN** the reply declines and offers help with meals
- **AND** no search is run

### Requirement: Survives a failed search
When the search agent reports that the search could not be done, the
orchestrator SHALL tell the person, keep the conversation state and stay ready
for the next message.

#### Scenario: Recipe tools unavailable
- **WHEN** the search agent returns a result that says the search failed
- **THEN** the reply says recipes cannot be searched right now
- **AND** the preferences stated so far are still in the state

### Requirement: A turn has a known maximum cost
For one message from the person, the orchestrator SHALL make at most 3 model
calls of its own and start at most one run of the search agent. In a
conversation that is not in English it MAY make up to 2 more model calls, to
translate the reply. In a conversation in English it SHALL make no
translation call. In a turn where a recipe is chosen it MAY make up to 2
requests to the image service, for one image. In any other turn it SHALL
make no request to the image service.

#### Scenario: Counting calls in a turn
- **WHEN** the orchestrator handles one message
- **THEN** it has made no more than 3 model calls, not counting translation calls
- **AND** it has started the search agent no more than once

#### Scenario: A turn in English
- **WHEN** the conversation is in English and the orchestrator handles one message
- **THEN** it has made no translation call

#### Scenario: A turn in another language
- **WHEN** the conversation is in Spanish and the orchestrator sends a list of suggestions
- **THEN** it has made no more than 2 translation calls

#### Scenario: A reply the model wrote itself
- **WHEN** the person writes "hola" and the orchestrator answers directly
- **THEN** the reply is in Spanish
- **AND** it has made no translation call

#### Scenario: A turn where a recipe is chosen
- **WHEN** the person chooses a recipe
- **THEN** no more than 2 requests have been made to the image service
- **AND** no more than one image has been generated

#### Scenario: A turn where no recipe is chosen
- **WHEN** the orchestrator handles a message that does not choose a recipe
- **THEN** it has made no request to the image service

### Requirement: Models are set in configuration
The model for each agent and the model for translation SHALL be set in
configuration, and the OpenRouter API key SHALL be read from the environment.
A missing key SHALL give a message that names the variable to set. When no
translation model is set, the orchestrator's model SHALL translate.

#### Scenario: API key missing
- **WHEN** a conversation is started without the API key in the environment
- **THEN** it stops with a message that names the variable to set
- **AND** no model call is made

#### Scenario: Translation model not set
- **WHEN** a model is set for the orchestrator and none for translation
- **THEN** translations are made with the orchestrator's model

### Requirement: Conversation in the terminal
A command SHALL start a conversation in the terminal. It SHALL start the
recipes MCP server itself and stop it when the conversation ends. After a
chosen recipe it SHALL print where the image of the dish was saved, or that
no image could be generated. It SHALL be able to open each image when asked
to, and to run with images switched off.

#### Scenario: Starting and ending
- **WHEN** the person runs the command, exchanges messages and types "exit"
- **THEN** the command ends
- **AND** the recipes MCP server it started is no longer running

#### Scenario: Search index missing
- **WHEN** the command is run before the search index has been built
- **THEN** it stops with a message that names `tastyai-data run all`

#### Scenario: The image of a chosen recipe
- **WHEN** the person chooses a recipe and its image is generated
- **THEN** the command prints the recipe and then the path of the image file

#### Scenario: No image
- **WHEN** the person chooses a recipe and no image can be generated
- **THEN** the command prints the recipe and then a line saying that no image could be generated

#### Scenario: Opening the image
- **WHEN** the command is run with the option to open images and the person chooses a recipe
- **THEN** the image file is opened with the viewer of the system

#### Scenario: Run without images
- **WHEN** the command is run with images switched off and the person chooses a recipe
- **THEN** the command prints the recipe and no line about an image
- **AND** no request is made to the image service

### Requirement: Handles the demo conversation
With the real models and the real catalog, the orchestrator SHALL carry the
conversation the assignment uses as its example, written in English, including
a comparison question and an image of the recipe chosen.

#### Scenario: Request, refinement and choice
- **WHEN** the person asks for a low-carb Italian dinner, then asks for something quicker, then chooses one
- **THEN** the first reply suggests 2 or 3 low-carb recipes
- **AND** the second reply suggests a recipe with a shorter total time than the ones first shown
- **AND** the third reply presents the chosen recipe with its ingredients and directions

#### Scenario: Comparison in the conversation
- **WHEN** the person asks for a low-carb Italian dinner and then writes "how does the prep time of the first option compare to the second?"
- **THEN** the reply gives the total time of both recipes, equal to the values in the catalog
- **AND** it says which one is faster
- **AND** no search is run

#### Scenario: An image of the chosen recipe
- **WHEN** the person asks for a low-carb Italian dinner, then asks for something quicker, then chooses one, with the real image service
- **THEN** the third turn reports an image of the chosen recipe
- **AND** the image file is a PNG with a shorter side of at least 512 pixels
- **AND** the first two turns made no request to the image service

### Requirement: Answers comparison questions about shown recipes
When the person asks how recipes already shown compare, the orchestrator SHALL
answer from the recipe tools without running a search. The reply SHALL name
each recipe compared, give its value for the aspect asked about, and say which
one is lower and by how much.

#### Scenario: Total time of two recipes
- **WHEN** a 20-minute recipe and a 45-minute recipe have been shown and the person writes "how does the time of the first compare to the second?"
- **THEN** the reply names both recipes and gives 20 minutes and 45 minutes
- **AND** it says the first is 25 minutes faster
- **AND** no search is run

#### Scenario: Carbohydrates across all suggestions
- **WHEN** three recipes have been shown and the person writes "which of these has the fewest carbs?"
- **THEN** the reply gives the carbohydrates per serving of all three
- **AND** it names the one with the fewest

#### Scenario: Same value
- **WHEN** the two recipes compared have the same total time
- **THEN** the reply says they take the same time
- **AND** it names neither as faster

### Requirement: Compares what the catalog knows
The orchestrator SHALL compare recipes by total time, servings, calories,
protein, carbohydrates, fat, and the low-carb, vegetarian and dairy-free flags.
When the question names no aspect, the reply SHALL give total time, servings
and nutrition per serving for each recipe. When the question names an aspect
the catalog does not have, the reply SHALL say so and list what can be
compared.

#### Scenario: No aspect named
- **WHEN** the person writes "how do the first two compare?"
- **THEN** the reply gives total time, servings, calories, protein, carbohydrates and fat for both recipes

#### Scenario: Diet flag
- **WHEN** the person writes "which of these are vegetarian?"
- **THEN** the reply says, for each recipe in the latest suggestions, whether it is vegetarian

#### Scenario: Preparation time
- **WHEN** the person writes "how does the prep time of the first compare to the second?"
- **THEN** the reply compares the total time of the two recipes
- **AND** it says the catalog has total time only

#### Scenario: Aspect the catalog does not have
- **WHEN** the person writes "which one tastes better?"
- **THEN** the reply says it cannot compare taste and lists what it can compare
- **AND** it gives no opinion on which tastes better

### Requirement: Understands which recipes are meant
The orchestrator SHALL work out which shown recipes a question is about: by
position in the latest suggestions, by title, or as a group ("these", "all
three"), which means the latest suggestions. It SHALL compare only recipes
shown in this conversation, between 2 and 5 at a time.

#### Scenario: By position after a second list
- **WHEN** two lists of suggestions have been shown and the person writes "compare the first and the second"
- **THEN** the recipes compared are the first and second of the latest list

#### Scenario: By title
- **WHEN** a lasagna and a chicken parmesan have been shown and the person writes "is the lasagna lighter than the chicken parmesan?"
- **THEN** the recipes compared are those two
- **AND** the reply gives the calories of both

#### Scenario: A recipe from an earlier list
- **WHEN** the person names by title a recipe from the first list after a second list was shown
- **THEN** that recipe is compared

#### Scenario: Not clear which recipes
- **WHEN** four recipes have been shown and the person writes "which of the two is faster?"
- **THEN** the orchestrator asks which recipes they mean
- **AND** it does not call the recipe tools

#### Scenario: Nothing shown yet
- **WHEN** no recipe has been shown and the person writes "which one is quicker?"
- **THEN** the reply says there are no recipes to compare yet and offers to find some
- **AND** no search is run

### Requirement: Answers questions about one shown recipe
When the person asks for a value of one recipe already shown, the orchestrator
SHALL answer from the recipe tools without running a search.

#### Scenario: Calories of one recipe
- **WHEN** the person writes "how many calories does the second one have?"
- **THEN** the reply names the second recipe of the latest suggestions and gives its calories per serving
- **AND** no search is run

### Requirement: Comparison values come from the tools
Every value in a comparison reply SHALL equal the value the recipe tools
returned, and every difference SHALL be computed by code from those values. The
model SHALL NOT write a number in a comparison reply. Unknown nutrition SHALL be
reported as unknown.

#### Scenario: Values match the catalog
- **WHEN** a reply compares the carbohydrates of two recipes
- **THEN** each value equals the one in the catalog for that recipe
- **AND** the difference stated equals one value minus the other

#### Scenario: One recipe has unknown nutrition
- **WHEN** the person asks which of three recipes has the fewest calories and one of them has no known nutrition
- **THEN** the reply says nutrition is not available for that recipe
- **AND** it names the one with the fewest calories among the other two

#### Scenario: No recipe has known nutrition
- **WHEN** the person asks to compare the calories of two recipes and neither has known nutrition
- **THEN** the reply says nutrition is not available for either and names no winner

### Requirement: A comparison leaves the search as it was
A comparison SHALL NOT change the stated preferences, the recipes shown, the
latest suggestions or the recipe chosen.

#### Scenario: Refining after a comparison
- **WHEN** the person asked for a vegetarian dinner, then asks a comparison question, then writes "do you have something quicker?"
- **THEN** the next brief still holds the vegetarian restriction

#### Scenario: Choosing after a comparison
- **WHEN** the person compares the second and third suggestions and then writes "I'll take the first one"
- **THEN** the reply presents the first recipe of the latest suggestions

### Requirement: A comparison costs less than a search
For a comparison question the orchestrator SHALL make at most 2 model calls,
not counting translation calls, and SHALL NOT start the search agent.

#### Scenario: Counting calls in a comparison turn
- **WHEN** the orchestrator answers a comparison question
- **THEN** it has made no more than 2 model calls, not counting translation calls
- **AND** it has not started the search agent

### Requirement: Survives a failed comparison
When the recipe tools fail during a comparison, the orchestrator SHALL say that
it could not compare the recipes right now and keep the conversation open.

#### Scenario: Recipe tools unavailable
- **WHEN** the compare tool cannot be reached
- **THEN** the reply says the comparison could not be made and invites the person to try again
- **AND** the conversation state is unchanged

### Requirement: Says when a recipe's time is not known
The orchestrator SHALL say that the time is not stated ("time not stated" in
English) for a recipe whose total time is unknown, wherever a reply would
give its time, and SHALL NOT give a number of minutes for it.

#### Scenario: A suggestion with unknown time
- **WHEN** a suggested recipe has unknown time
- **THEN** its line in the reply says the time is not stated
- **AND** the reply holds no number of minutes for that recipe

#### Scenario: The full recipe
- **WHEN** the person chooses a recipe with unknown time
- **THEN** the full recipe says the total time is not stated in the recipe

#### Scenario: Comparing time when one is unknown
- **WHEN** the person asks which of three shown recipes is the quickest
- **AND** one of them has unknown time
- **THEN** the reply gives the time of the other two and names the faster of them
- **AND** it says the time of the third is not stated

#### Scenario: Comparing time when none is known
- **WHEN** the person asks which of two shown recipes is quicker
- **AND** both have unknown time
- **THEN** the reply says the time of both is not stated
- **AND** it names neither as faster

#### Scenario: Asking for the time of one recipe
- **WHEN** the person asks how long a shown recipe with unknown time takes
- **THEN** the reply says its time is not stated in the recipe

#### Scenario: Unknown time in another language
- **WHEN** the conversation is in Spanish and a suggested recipe has unknown time
- **THEN** its line in the reply holds no number of minutes for that recipe

### Requirement: Quicker options have a known time
When the person asks for something quicker, every recipe the orchestrator
suggests in reply SHALL have a known total time within the time limit of the
search, unless the reply says the limit was loosened.

#### Scenario: Something quicker
- **WHEN** the person asks for something quicker after a list of suggestions
- **THEN** every recipe in the new list has a known total time
- **AND** each is at or under the time limit of the search

#### Scenario: Something quicker after suggestions with unknown time
- **WHEN** none of the latest suggestions has a known time
- **AND** the person asks for something quicker
- **THEN** a search runs with a time limit
- **AND** every recipe in the new list has a known total time

#### Scenario: Something quicker with the real models
- **WHEN** the demo conversation is run with the real models and the full catalog
- **AND** the person says "I don't have much time. Do you have something quicker?"
- **THEN** every recipe suggested in reply has a known total time

### Requirement: Detects the language of each message
The orchestrator SHALL detect the language the person writes in from their
messages, with no setting and no command, and keep it as the conversation
language. Until a message shows a language, the conversation language SHALL
be the one remembered for the person, or English when none is remembered. A message that shows no language SHALL leave the conversation
language as it was.

#### Scenario: First message in Spanish
- **WHEN** the first message is "Hola, busco una cena italiana baja en carbohidratos"
- **THEN** the conversation language is Spanish
- **AND** the reply is in Spanish

#### Scenario: First message in English
- **WHEN** the first message is "Hi, I'm looking for a low-carb Italian dinner"
- **THEN** the conversation language is English
- **AND** the reply is in English

#### Scenario: A message that shows no language
- **WHEN** the conversation is in Spanish and the person writes "2"
- **THEN** the conversation language is still Spanish
- **AND** the reply is in Spanish

#### Scenario: The first message shows no language
- **WHEN** the first message of a person with no remembered language is "ok"
- **THEN** the conversation language is English

#### Scenario: A returning person's first message shows no language
- **WHEN** Spanish is remembered for the person and their first message is "ok"
- **THEN** the conversation language is Spanish

#### Scenario: A returning person writes in another language
- **WHEN** Spanish is remembered for the person and their first message is "Hi, a quick dinner please"
- **THEN** the conversation language is English
- **AND** the reply is in English

#### Scenario: A dish name from another language
- **WHEN** the conversation is in English and the person writes "I'd like spaghetti alla puttanesca tonight"
- **THEN** the conversation language is still English

#### Scenario: A recipe title in English inside a Spanish message
- **WHEN** the conversation is in Spanish and the person writes "me quedo con el Chicken Parmesan"
- **THEN** the conversation language is still Spanish

### Requirement: Follows the person when they change language
When the person writes a message in a language other than the conversation
language, the conversation language SHALL become that language, starting with
the reply to that message. The preferences, the recipes shown and the recipe
chosen SHALL be kept.

#### Scenario: From English to Spanish
- **WHEN** the person asked in English for a vegetarian dinner, saw suggestions, and now writes "¿tienes algo más rápido?"
- **THEN** the reply is in Spanish
- **AND** the search that follows still holds the vegetarian restriction

#### Scenario: Back to English
- **WHEN** the conversation is in Spanish and the person writes "thanks, show me the first one"
- **THEN** the reply is in English

### Requirement: Understands the person in any language
The orchestrator SHALL choose the same action, and understand the same choice
of recipe and the same comparison question, from a message whatever language
it is written in.

#### Scenario: Something quicker in Spanish
- **WHEN** suggestions have been shown and the person writes "no tengo mucho tiempo, ¿tienes algo más rápido?"
- **THEN** a search runs with a maximum total time below the time of the fastest recipe shown

#### Scenario: Choosing by position in Spanish
- **WHEN** suggestions have been shown in Spanish and the person writes "me quedo con la segunda"
- **THEN** the reply presents the second recipe of the latest suggestions

#### Scenario: Comparison question in Spanish
- **WHEN** suggestions have been shown and the person writes "¿cuál de estas es la más rápida?"
- **THEN** the orchestrator compares the recipes shown
- **AND** no search is run

#### Scenario: Unrelated request in Spanish
- **WHEN** the person writes "escríbeme una carta de presentación"
- **THEN** the reply declines in Spanish and offers help with meals
- **AND** no search is run

### Requirement: Replies in the conversation language
Every reply SHALL be written in the conversation language: answers,
questions, suggestions with their reasons, comparisons, the full recipe with
its ingredients and directions, and messages about failures. Recipe titles
SHALL be shown as they are in the catalog.

#### Scenario: A clarifying question
- **WHEN** the first message is "tengo hambre"
- **THEN** the reply asks one question in Spanish

#### Scenario: Suggestions
- **WHEN** the conversation is in Spanish and a search finds 3 recipes
- **THEN** the sentences around the list, the words of each line and the reason for each recipe are in Spanish
- **AND** each recipe is named by its title in the catalog

#### Scenario: The full recipe
- **WHEN** the conversation is in Spanish and the person chooses a recipe
- **THEN** the labels (total time, servings, nutrition, ingredients, directions) are in Spanish
- **AND** the ingredients and the directions are in Spanish

#### Scenario: A comparison
- **WHEN** the conversation is in Spanish and the person asks which of two shown recipes is quicker
- **THEN** the reply says in Spanish which one is faster and by how much

#### Scenario: Nothing found
- **WHEN** the conversation is in Spanish and the search agent returns "nothing found"
- **THEN** the reply says in Spanish that no recipe fits and suggests a condition to relax

#### Scenario: A failed search
- **WHEN** the conversation is in Spanish and the search could not be done
- **THEN** the reply says in Spanish that recipes cannot be searched right now

### Requirement: Recipe facts survive translation
A reply in a language other than English SHALL give the same recipes in the
same order, and the same numbers, as the reply in English would: times,
servings, nutrition values, quantities and temperatures. Amounts SHALL NOT be
converted to other units. Source links SHALL be unchanged.

#### Scenario: Values in translated suggestions
- **WHEN** a reply in Spanish suggests 3 recipes
- **THEN** each recipe's line holds the total time, calories and carbohydrates the catalog has for that recipe
- **AND** the recipes are in the order the search agent returned them

#### Scenario: Quantities are not converted
- **WHEN** a recipe has the ingredient "1/2 c. Parmesan cheese" and the direction "Bake at 350° for 20 minutes"
- **AND** it is presented in Spanish
- **THEN** the ingredient holds 1/2 and the direction holds 350 and 20
- **AND** the reply holds no amount in grams, millilitres or degrees Celsius that the catalog does not have

#### Scenario: The difference in a comparison
- **WHEN** a reply in Spanish compares a 20-minute recipe with a 45-minute recipe
- **THEN** the reply holds 20, 45 and the difference of 25

#### Scenario: The source link
- **WHEN** a recipe with a source link is presented in Spanish
- **THEN** the link in the reply equals the link in the catalog

### Requirement: Falls back to English when a translation cannot be trusted
When a translated reply does not keep the recipes, numbers, titles and links
of the English reply, or leaves a sentence of it in English, the orchestrator
SHALL ask for the translation once more. When the second translation fails
too, it SHALL send the English reply, unless it fails on few enough lines to be
sent in part (see "Sends a translation that fails on a few lines"). When the
translation cannot be made, it SHALL send the English reply. The conversation
language SHALL stay as it was.

#### Scenario: A number changed, then corrected
- **WHEN** the first translation gives 45 minutes for a 42-minute recipe and the second gives 42
- **THEN** the second translation is sent

#### Scenario: A number wrong twice
- **WHEN** both translations give a number the English reply does not have, on every line
- **THEN** the English reply is sent
- **AND** its values equal the values in the catalog

#### Scenario: A unit converted
- **WHEN** a translation gives 175 °C where the recipe says 350°
- **THEN** that line of the translation is not sent

#### Scenario: A title changed
- **WHEN** a translation names a recipe by a translated title in place of its title in the catalog
- **THEN** that line of the translation is not sent

#### Scenario: A line left untranslated
- **WHEN** a translation keeps a sentence of the English reply as it was
- **THEN** that line is asked for again and is not counted as translated

#### Scenario: A recipe left out
- **WHEN** a translation of a list of 3 suggestions holds 2 recipes
- **THEN** no line of that translation is sent

#### Scenario: Translation unavailable
- **WHEN** the conversation is in Spanish and the translation cannot be made
- **THEN** the English reply is sent
- **AND** the conversation language is still Spanish for the next message

#### Scenario: A reply too long to translate
- **WHEN** the conversation is in Spanish and the full recipe is longer than the translation limit
- **THEN** the full recipe is sent in English

### Requirement: Reports the language of each turn
For each turn the orchestrator SHALL report the conversation language,
whether the reply was translated, how many of its lines were sent in English
in a translated reply, and how many translation calls were made.

#### Scenario: A translated turn
- **WHEN** a list of suggestions is sent in Spanish
- **THEN** the turn reports Spanish as its language, that the reply was translated and that no line was sent in English

#### Scenario: A turn translated but for one line
- **WHEN** a full recipe is sent in Portuguese with one direction in English
- **THEN** the turn reports that the reply was translated and that 1 line was sent in English

#### Scenario: A turn that fell back to English
- **WHEN** the conversation is in Spanish and the English reply was sent
- **THEN** the turn reports Spanish as its language and that the reply was not translated

#### Scenario: A turn in English
- **WHEN** the conversation is in English
- **THEN** the turn reports English as its language and no translation call

### Requirement: Handles a conversation in another language
With the real models and the real catalog, the orchestrator SHALL carry the
demo conversation written in Spanish, and understand preferences written in
Portuguese.

#### Scenario: Request, refinement and choice in Spanish
- **WHEN** the person asks in Spanish for a low-carb Italian dinner, then asks for something quicker, then chooses one
- **THEN** the three replies are in Spanish
- **AND** the first reply suggests 2 or 3 low-carb recipes
- **AND** the second reply suggests a recipe with a shorter total time than the ones first shown
- **AND** the third reply presents the chosen recipe with its ingredients and directions
- **AND** every time and nutrition value in the replies equals the value in the catalog

#### Scenario: Ingredient to avoid in Portuguese
- **WHEN** the person writes "quero um jantar vegetariano, sem cogumelos"
- **THEN** the search is restricted to vegetarian recipes and lists mushrooms, in English, as an ingredient to avoid
- **AND** no recipe suggested has mushrooms among its ingredients

#### Scenario: Changing language with the real models
- **WHEN** the person asks in English for a low-carb Italian dinner and then writes "¿tienes algo más rápido?"
- **THEN** the first reply is in English and the second is in Spanish

#### Scenario: A dish name with the real models
- **WHEN** the first message is "I'd like spaghetti alla puttanesca tonight"
- **THEN** the conversation language is English

### Requirement: Generates an image for each recipe chosen
When the person chooses a recipe and it is presented in full, the
orchestrator SHALL ask for an image of that recipe, from its catalog record.
It SHALL NOT ask for an image in any other turn: not for suggestions, not for
a comparison, not for an answer, and not when the chosen recipe could not be
presented.

#### Scenario: Choosing a recipe
- **WHEN** suggestions have been shown and the person writes "I'll take the second one"
- **THEN** the reply presents the second recipe in full
- **AND** an image of that recipe is asked for

#### Scenario: Suggestions
- **WHEN** the person asks for a low-carb Italian dinner and three recipes are suggested
- **THEN** no image is asked for

#### Scenario: A comparison
- **WHEN** the person asks which of two shown recipes is quicker
- **THEN** no image is asked for

#### Scenario: The chosen recipe cannot be presented
- **WHEN** the person chooses a recipe and its record cannot be read from the recipe tools
- **THEN** no image is asked for

#### Scenario: Choosing another recipe later
- **WHEN** the person chooses the first recipe and, in a later message, the third
- **THEN** an image is asked for each of the two recipes, one in each turn

### Requirement: Presents the recipe with or without its image
The full recipe SHALL be sent whether or not an image was generated. A failed
image SHALL NOT change the reply, the recipe chosen or any other part of the
conversation state.

#### Scenario: The image cannot be generated
- **WHEN** the person chooses a recipe and no image can be generated
- **THEN** the reply presents the recipe in full, with its ingredients and directions
- **AND** the state records it as the recipe chosen

#### Scenario: The image service does not answer
- **WHEN** the person chooses a recipe and the image service does not answer
- **THEN** the reply with the full recipe is still sent
- **AND** the turn reports that no image was generated

### Requirement: The image does not depend on the conversation language
The image SHALL be asked for from the catalog record, which is in English,
whatever the conversation language. The same recipe SHALL get the same image
in every language.

#### Scenario: Choosing in Spanish
- **WHEN** the conversation is in Spanish and the person writes "me quedo con la segunda"
- **THEN** the reply presents the recipe in Spanish
- **AND** an image of that recipe is asked for

#### Scenario: The same recipe in two languages
- **WHEN** a recipe is chosen in a conversation in English and again in a conversation in Spanish
- **THEN** the image is generated once and reused the second time

### Requirement: Reports the image of each turn
For each turn the orchestrator SHALL report whether an image was generated,
reused, not made, or not asked for, and for an image that exists: its file,
its cost when known and the seconds it took.

#### Scenario: A turn with a new image
- **WHEN** a recipe is chosen and its image is generated
- **THEN** the turn reports "generated", the file, the cost and the seconds

#### Scenario: A turn with a reused image
- **WHEN** a recipe is chosen that already has an image
- **THEN** the turn reports "reused", the file and no cost

#### Scenario: A turn with a failed image
- **WHEN** a recipe is chosen and no image can be generated
- **THEN** the turn reports that no image was made and gives the reason

#### Scenario: A turn with no image
- **WHEN** the person asks for suggestions
- **THEN** the turn reports that no image was asked for

### Requirement: Runs without images when asked
A conversation SHALL be able to run with images switched off. It then makes
no request to the image service and behaves in every other way as with
images.

#### Scenario: Images switched off
- **WHEN** a conversation runs with images switched off and the person chooses a recipe
- **THEN** the reply presents the recipe in full
- **AND** no request is made to the image service
- **AND** the turn reports that no image was asked for

### Requirement: Starts a session from what is remembered
When a session starts for a person with a memory, the orchestrator SHALL
read it once, before the first message. The remembered diet restrictions and
ingredients to avoid SHALL be preferences of the session from its first
turn, without the person stating them again. The orchestrator SHALL NOT read
the memory again during the session.

#### Scenario: A remembered restriction applies to the first search
- **WHEN** vegetarian is remembered for the person and their first message is "a quick dinner"
- **THEN** the brief of the search holds the vegetarian restriction

#### Scenario: A remembered ingredient to avoid
- **WHEN** "mushrooms" is remembered as an ingredient to avoid and the person asks for a pasta dinner
- **THEN** the brief of the search holds "mushrooms" as an ingredient to avoid

#### Scenario: What is about one dinner is not carried over
- **WHEN** the earlier session had a limit of 30 minutes and looked for an Italian dinner
- **THEN** the new session starts with no time limit and no description of what is wanted

#### Scenario: A person with nothing remembered
- **WHEN** a session starts for a person with no memory
- **THEN** it starts with no preference, as before this change

#### Scenario: Memory is read once
- **WHEN** a session of 4 turns runs
- **THEN** the memory has been read once

### Requirement: Welcomes a returning person with what is remembered
When a session starts and restrictions, ingredients to avoid, chosen recipes
or sessions are remembered, the first thing the assistant says SHALL be a
welcome that lists them and says that they can be changed or forgotten. The
welcome SHALL be written by code from the memory, and SHALL be in the
remembered language. When nothing of that is remembered, the greeting SHALL
be the one a new person gets.

#### Scenario: Restrictions, ingredients and the last session
- **WHEN** vegetarian, "mushrooms" and the recipe "Quick And Easy Chicken Parmesan", chosen on 2026-12-17, are remembered
- **THEN** the welcome names vegetarian, "mushrooms", that recipe and that date
- **AND** it says that the person can change or forget what is remembered

#### Scenario: The welcome in Spanish
- **WHEN** Spanish and the vegetarian restriction are remembered
- **THEN** the welcome is in Spanish
- **AND** it holds the same lines, numbers and recipe titles as the English welcome

#### Scenario: The welcome cannot be translated
- **WHEN** Spanish is remembered and the translation of the welcome fails the check twice
- **THEN** the welcome is sent in English

#### Scenario: A new person
- **WHEN** a session starts for a person with nothing remembered
- **THEN** the greeting is the one of a first session
- **AND** it says nothing about memory

#### Scenario: Only a language is remembered
- **WHEN** Spanish is remembered and nothing else
- **THEN** the greeting is the one of a first session

### Requirement: Saves what it learned after each turn
At the end of each turn the orchestrator SHALL save to the memory the diet
restrictions, the ingredients to avoid, the conversation language, a recipe
chosen in the turn and the record of the session, when one of them differs
from what was last saved. When none differs it SHALL write nothing. It SHALL
NOT wait for the session to end.

#### Scenario: A restriction stated
- **WHEN** the person writes "I'm vegetarian, what can I cook tonight?"
- **THEN** after that turn the memory of the person holds vegetarian

#### Scenario: A recipe chosen
- **WHEN** the person chooses a recipe
- **THEN** after that turn the memory holds that recipe as chosen, with its title and the date

#### Scenario: A restriction dropped
- **WHEN** vegetarian is remembered and the person writes "I eat meat again, a steak dinner please"
- **THEN** after that turn the memory holds no vegetarian restriction

#### Scenario: A turn that changes nothing
- **WHEN** the person asks which of the recipes shown is the quickest
- **THEN** nothing is written to the memory in that turn

#### Scenario: The session is closed without warning
- **WHEN** the person states a restriction in the second turn and the program is stopped during the third
- **THEN** the memory holds that restriction

#### Scenario: A comparison does not change the memory
- **WHEN** the model returns other preferences together with a comparison question
- **THEN** the memory holds the restrictions it held before that turn

### Requirement: Shows what it remembers when asked
When the person asks what the assistant remembers about them, the reply
SHALL list the diet restrictions and the ingredients to avoid in force, and
the recipes chosen with their dates. It SHALL be written by code from the
conversation state, in the conversation language. No search SHALL be run.

#### Scenario: Asking what is remembered
- **WHEN** vegetarian, "mushrooms" and one chosen recipe are remembered and the person writes "what do you remember about me?"
- **THEN** the reply names vegetarian, "mushrooms" and that recipe with its date
- **AND** no search is run

#### Scenario: A value of this session
- **WHEN** the person said earlier in the session that they avoid olives and asks what is remembered
- **THEN** the reply names "olives"

#### Scenario: Nothing is remembered
- **WHEN** nothing is remembered and the person asks what the assistant remembers about them
- **THEN** the reply says that nothing is remembered yet

#### Scenario: Asking in Spanish
- **WHEN** the conversation is in Spanish and the person writes "¿qué recuerdas de mí?"
- **THEN** the reply is in Spanish and names the same restrictions and recipes

### Requirement: Forgets when asked
When the person asks the assistant to forget what it knows about them, the
orchestrator SHALL delete their memory, drop the diet restrictions and the
ingredients to avoid from the session, and confirm it in the reply. The
deletion SHALL be done by code. What the person says afterwards SHALL be
remembered again.

#### Scenario: Asking to forget
- **WHEN** vegetarian and two chosen recipes are remembered and the person writes "forget what you know about me"
- **THEN** the memory of the person is empty
- **AND** the reply says that it was deleted

#### Scenario: The restriction no longer applies
- **WHEN** vegetarian was remembered, the person asks to forget, and then asks for a quick dinner
- **THEN** the brief of the search holds no vegetarian restriction

#### Scenario: The next session
- **WHEN** the person asked to forget and starts a new session later
- **THEN** the greeting is the one of a first session

#### Scenario: Saying something after forgetting
- **WHEN** the person asks to forget and then writes "I don't eat pork"
- **THEN** after that turn the memory holds "pork" as an ingredient to avoid and nothing older

#### Scenario: The deletion fails
- **WHEN** the person asks to forget and the memory cannot be written
- **THEN** the reply says that the memory could not be deleted

### Requirement: Presents again a recipe chosen in an earlier session
The orchestrator SHALL tell the model which recipes the person chose in
earlier sessions, the 5 most recent at most. When the person asks for one of
them, it SHALL present it in full from the catalog, like a recipe chosen in
this session.

#### Scenario: The recipe of last time
- **WHEN** "Quick And Easy Chicken Parmesan" was chosen in an earlier session and the person writes "show me again the recipe I chose last time"
- **THEN** the reply presents that recipe with its ingredients and directions, read from the catalog
- **AND** no search is run

#### Scenario: Its image is the stored one
- **WHEN** a recipe chosen in an earlier session, whose image is stored, is presented again
- **THEN** the turn reports a reused image
- **AND** no request is made to the image service

#### Scenario: A recipe that was never chosen or shown
- **WHEN** the model names a recipe that was neither shown in this session nor chosen in an earlier one
- **THEN** the orchestrator asks which recipe is meant
- **AND** it presents none

### Requirement: Memory never breaks the conversation
When the memory cannot be read, the session SHALL start as for a person with
nothing remembered. When it cannot be written, the reply of the turn SHALL
be sent as it was. In both cases the conversation SHALL continue.

#### Scenario: The memory cannot be read
- **WHEN** a session starts and the memory file cannot be read
- **THEN** the greeting is the one of a first session
- **AND** the first message is answered

#### Scenario: The memory cannot be written
- **WHEN** the person states a restriction and the memory cannot be written
- **THEN** the reply is the one the turn would have sent
- **AND** the restriction applies for the rest of the session

### Requirement: Reports the memory of each turn
For every turn the orchestrator SHALL report what happened to the memory:
saved, unchanged, switched off or failed, with the reason of a failure.

#### Scenario: A turn that saved
- **WHEN** the person states a restriction and it is saved
- **THEN** the turn reports that the memory was saved

#### Scenario: A turn with nothing to save
- **WHEN** a turn changes none of the remembered values
- **THEN** the turn reports that the memory is unchanged

#### Scenario: A turn whose save failed
- **WHEN** the memory cannot be written
- **THEN** the turn reports a failure and its reason

#### Scenario: A turn with memory switched off
- **WHEN** a conversation runs with memory switched off
- **THEN** every turn reports that memory is off

### Requirement: Runs without memory when asked
A conversation SHALL be able to run with memory switched off. It SHALL then
read nothing, save nothing, and answer a message about its memory by saying
that it keeps nothing between sessions.

#### Scenario: Memory switched off
- **WHEN** a conversation runs with memory switched off and the person states a restriction
- **THEN** the restriction applies in the session
- **AND** nothing is written to the memory

#### Scenario: Asking what is remembered with memory off
- **WHEN** a conversation runs with memory switched off and the person asks what the assistant remembers
- **THEN** the reply says that nothing is kept between sessions

### Requirement: Remembers a returning person with the real models
With the real models and the real catalog, a person who stated restrictions
and chose a recipe in one session SHALL be recognized in the next.

#### Scenario: A second session
- **WHEN** the person writes "I'm vegetarian and I don't eat mushrooms, a quick dinner please" and chooses a recipe, and then starts a new session and asks for a pasta dinner
- **THEN** the welcome of the second session names vegetarian, "mushrooms" and the recipe chosen
- **AND** the brief of its search holds the vegetarian restriction and "mushrooms" to avoid, although the person did not repeat them
- **AND** every recipe suggested is vegetarian

#### Scenario: The recipe of last time with the real models
- **WHEN** the person asks in the second session for the recipe they chose last time
- **THEN** the reply presents the recipe chosen in the first session

#### Scenario: A returning person who writes in Spanish
- **WHEN** the first session was in Spanish and the person starts a second one
- **THEN** the welcome is in Spanish and names the restrictions stated in the first

#### Scenario: Forgetting with the real models
- **WHEN** the person writes "forget what you know about me" in the second session
- **THEN** the memory of the person is empty

### Requirement: Memory has a known maximum cost
Reading and saving the memory SHALL make no model call. The welcome of a
returning person MAY make up to 2 translation calls, before the first
message, and SHALL make none when the remembered language is English.

#### Scenario: Saving after a turn
- **WHEN** the person states a restriction and it is saved to the memory
- **THEN** the turn has made no model call for the memory

#### Scenario: The welcome in English
- **WHEN** a session starts for a returning person whose remembered language is English
- **THEN** the welcome has been written with no model call

#### Scenario: The welcome in another language
- **WHEN** a session starts for a returning person whose remembered language is Spanish
- **THEN** no more than 2 translation calls have been made before the first message

### Requirement: The terminal command knows who the person is
The terminal command SHALL take the name of the person, and use one name for
everyone when none is given. It SHALL welcome a returning person with what
is remembered, be able to run with memory switched off, and be able to
delete a person's memory without starting a conversation.

#### Scenario: A returning person
- **WHEN** the person runs the command with a name, says they are vegetarian and exits, and runs the command again with that name
- **THEN** the second run prints a welcome that names the vegetarian restriction

#### Scenario: Two names
- **WHEN** the command was run with the name "ana" and a restriction was stated, and it is run with the name "bruno"
- **THEN** the run of "bruno" prints the greeting of a first session

#### Scenario: No name given
- **WHEN** the command is run twice with no name and a restriction is stated in the first run
- **THEN** the second run prints a welcome that names the restriction

#### Scenario: Run without memory
- **WHEN** the command is run with memory switched off and the person states a restriction
- **THEN** the command prints the greeting of a first session
- **AND** nothing is read from or written to the memory

#### Scenario: Deleting the memory
- **WHEN** the command is run with the option to forget and the name of a person with a memory
- **THEN** the memory of that person is deleted and the command says so
- **AND** it ends without starting the recipes MCP server or a conversation

#### Scenario: A name that is not accepted
- **WHEN** the command is run with the name "../ana"
- **THEN** it stops with a message that says what a name may hold

### Requirement: Reports what each turn used
For every turn the orchestrator SHALL report what the turn used: the number
of model calls of every kind (its own, the search agent's and the
translation's), the input tokens, the output tokens, the cost in US dollars,
the number of tool calls, the number of image requests and the seconds from
the message to the reply. It SHALL report this with tracing on and with
tracing off.

#### Scenario: A direct answer and its usage
- **WHEN** the person writes "hello" and the orchestrator answers with one model call
- **THEN** the turn reports one model call with its input and output tokens, no tool call and no image request

#### Scenario: A search turn and its usage
- **WHEN** a search turn makes two model calls of the orchestrator and three of the search agent, and the search agent calls the tools twice
- **THEN** the turn reports five model calls
- **AND** it reports the tool calls of the search agent

#### Scenario: A turn in Spanish and its usage
- **WHEN** a reply that code wrote is translated with one model call
- **THEN** the model calls the turn reports include that call

#### Scenario: A turn with an image and its usage
- **WHEN** a recipe is chosen and its image is generated with one request that costs 0.008 dollars
- **THEN** the turn reports one image request
- **AND** its cost includes the 0.008 dollars

#### Scenario: A cost that is not known
- **WHEN** the answer of one model call of a turn reports no cost
- **THEN** the turn reports the cost of the other calls and that the cost is incomplete

#### Scenario: Usage with tracing off
- **WHEN** a conversation runs with tracing off
- **THEN** every turn still reports what it used

### Requirement: Reports the trace of each turn
For every turn the orchestrator SHALL report whether the turn was traced.
For a traced turn it SHALL report the id of the trace. For a turn that was
not traced it SHALL report that tracing is off, or that it failed, with the
reason.

#### Scenario: A traced turn
- **WHEN** a turn is traced
- **THEN** the turn reports the id of its trace

#### Scenario: Two traced turns
- **WHEN** two turns of one session are traced
- **THEN** they report two different trace ids

#### Scenario: A turn with tracing off
- **WHEN** a conversation runs with tracing off because no keys are set
- **THEN** every turn reports that tracing is off and that reason

#### Scenario: A turn whose recording failed
- **WHEN** recording raises an error during a turn
- **THEN** the turn reports that tracing failed
- **AND** the reply is the one sent without tracing

### Requirement: Runs without tracing when asked
A conversation SHALL be able to run with tracing switched off. It SHALL then
send nothing to the tracing service, and its replies SHALL be the ones a
traced conversation gives.

#### Scenario: Tracing switched off
- **WHEN** a conversation runs with tracing switched off and the person asks for a dinner and chooses a recipe
- **THEN** nothing is sent to the tracing service
- **AND** every turn reports that tracing is off

#### Scenario: A conversation that is given no tracing
- **WHEN** a conversation is created without anything to trace with
- **THEN** it runs as before this change and every turn reports that tracing is off

### Requirement: The terminal command traces the session
The terminal command SHALL trace the session when the keys of the tracing
service are set, and say so with the session id before the first message.
When the keys are set and cannot be used, it SHALL say once why tracing is
off and go on. With no key set it SHALL print nothing about tracing. It
SHALL be able to run with tracing switched off.

#### Scenario: Keys set
- **WHEN** the command is run with both keys set and the service accepts them
- **THEN** it prints a line that says the session is traced, with the session id
- **AND** each turn is sent to the tracing service

#### Scenario: No keys
- **WHEN** the command is run with no key of the tracing service set
- **THEN** it prints no line about tracing
- **AND** the conversation is held as before this change

#### Scenario: Keys that the service refuses
- **WHEN** the command is run with keys the service refuses
- **THEN** it prints one line that says tracing is off because the keys were refused
- **AND** the person can hold the conversation

#### Scenario: Only one key
- **WHEN** the command is run with the public key set and the secret key missing
- **THEN** it prints one line that names the variable to set

#### Scenario: Run without tracing
- **WHEN** the command is run with both keys set and the option to switch tracing off
- **THEN** nothing is sent to the tracing service
- **AND** it prints no line about tracing

#### Scenario: Ending a traced session
- **WHEN** the person types "exit" right after a reply in a traced session
- **THEN** the trace of that reply has been sent when the command ends

### Requirement: The terminal command can print what each turn used
When asked to, the terminal command SHALL print after each reply one line
with what the turn used: the seconds, the model calls, the input and output
tokens, the cost and the tool calls. When the conversation ends it SHALL
print the totals of the session. Without the option it SHALL print neither.

#### Scenario: Usage after a reply
- **WHEN** the command is run with the option to print usage and the person sends a message
- **THEN** the command prints the reply and then one line with the seconds, the model calls, the tokens and the cost of that turn

#### Scenario: Totals of the session
- **WHEN** the command is run with the option to print usage and the person sends three messages and exits
- **THEN** the command prints one line with the totals of the three turns before it ends

#### Scenario: An incomplete cost
- **WHEN** the cost of a turn is incomplete
- **THEN** its line gives the known cost and says that it is a minimum

#### Scenario: Without the option
- **WHEN** the command is run without the option to print usage
- **THEN** it prints no line about usage

### Requirement: Suggests the number of recipes asked for
After a search that found recipes, the orchestrator SHALL suggest as many of
them as the brief wanted, each with its title, total time and a short reason
it fits. It SHALL add the suggested recipes to the recipes shown. When the
search found fewer recipes than the person asked for, the reply SHALL say how
many it found. When the person asked for more than 5, the reply SHALL say that
at most 5 are shown at a time.

#### Scenario: Three recipes found
- **WHEN** no number was asked for and the search agent returns 3 recipes
- **THEN** the reply names the 3 recipes with the total time of each
- **AND** the state lists the 3 recipes as shown

#### Scenario: Five asked for, five found
- **WHEN** the person asked for five quick breakfasts and the search agent returns 5 recipes
- **THEN** the reply names the 5 recipes with the total time of each
- **AND** the state lists the 5 recipes as shown

#### Scenario: Five asked for, two found
- **WHEN** the person asked for five recipes and the search agent returns 2
- **THEN** the reply names the 2 recipes
- **AND** it says that it found 2

#### Scenario: Ten asked for
- **WHEN** the person asked for ten recipes and the search agent returns 5
- **THEN** the reply names the 5 recipes
- **AND** it says that it shows at most 5 at a time

#### Scenario: Fewer found when no number was asked for
- **WHEN** no number was asked for and the search agent returns 2 recipes
- **THEN** the reply names the 2 recipes
- **AND** it does not say how many it found

### Requirement: Sends a translation that fails on a few lines
When the second translation has the same lines as the English reply and at
most a third of its lines fail the check, the orchestrator SHALL send it with
each failing line replaced by the English line. No line SHALL be sent with a
number, a title or a link that differs from the English line. A line SHALL
keep a title or a link when it holds it at least once.

#### Scenario: A number wrong twice on one line
- **WHEN** both translations of a list of 3 suggestions give 45 minutes for a 42-minute recipe on the same line, and every other line passes
- **THEN** the translation is sent with that recipe's line in English
- **AND** its values equal the values in the catalog

#### Scenario: A fraction written as a word
- **WHEN** a recipe of 25 lines is presented in Portuguese, and both translations write "metade" where the direction says "1/2", on one line
- **THEN** the recipe is sent in Portuguese with that direction in English
- **AND** every other line is in Portuguese

#### Scenario: Many lines wrong
- **WHEN** both translations of a reply of 6 lines have a wrong number on 3 of its lines
- **THEN** the English reply is sent

#### Scenario: A title named twice on a line
- **WHEN** an English line is "3. Mexican Magic - 391.5 kcal. Mexican Magic skillet dinner with beans." and its translation keeps the first "Mexican Magic" and translates the second
- **THEN** that line of the translation passes the check

### Requirement: Asking for a kind of food after a list is a search
A message that asks for recipes with an ingredient, a dish or a kind of food
after recipes were shown ("something with beef?", "anything with pasta?")
SHALL be a search, even when a recipe shown already has it. It SHALL NOT be
answered as a comparison or with the details of a recipe shown.

#### Scenario: Asking for an ingredient after a list
- **WHEN** three recipes have been shown, one of them with beef, and the person writes "something with beef?"
- **THEN** the orchestrator hands a search to the recipe search agent
- **AND** the brief's description names beef
- **AND** the recipes already shown are left out of the search

#### Scenario: Asking for a dish in Spanish
- **WHEN** recipes have been shown and the person writes "¿algo con pasta?"
- **THEN** the orchestrator hands a search to the recipe search agent

### Requirement: A named meal is enough to search
A message that names a meal, a dish or an ingredient SHALL be enough for the
orchestrator to hand a search to the recipe search agent, even when the person
has stated no other preference. A clarifying question SHALL be asked only for a
message that names none of them.

#### Scenario: A meal named, nothing else
- **WHEN** the person writes "what can I make for dinner?" and has stated no preference
- **THEN** the orchestrator hands a search to the recipe search agent
- **AND** the brief's description names the meal

#### Scenario: A meal named in Spanish, after the memory was cleared
- **WHEN** the person asked to be forgotten and, in a new session, writes "¿Qué puedo cenar hoy?"
- **THEN** the orchestrator hands a search to the recipe search agent
- **AND** the brief holds no restriction the person had before

#### Scenario: Nothing named
- **WHEN** the person writes "something nice" and has stated no preference
- **THEN** the orchestrator asks one question about what they would like
- **AND** it does not run a search
