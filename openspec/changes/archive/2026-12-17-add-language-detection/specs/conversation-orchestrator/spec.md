## ADDED Requirements

### Requirement: Detects the language of each message
The orchestrator SHALL detect the language the person writes in from their
messages, with no setting and no command, and keep it as the conversation
language. Until a message shows a language, the conversation language SHALL
be English. A message that shows no language SHALL leave the conversation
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
- **WHEN** the first message is "ok"
- **THEN** the conversation language is English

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
SHALL ask for the translation once more. When the second translation fails too, or when the translation cannot
be made, it SHALL send the English reply. The conversation language SHALL
stay as it was.

#### Scenario: A number changed, then corrected
- **WHEN** the first translation gives 45 minutes for a 42-minute recipe and the second gives 42
- **THEN** the second translation is sent

#### Scenario: A number wrong twice
- **WHEN** both translations give a number the English reply does not have
- **THEN** the English reply is sent
- **AND** its values equal the values in the catalog

#### Scenario: A unit converted
- **WHEN** a translation gives 175 °C where the recipe says 350°
- **THEN** that translation is not sent

#### Scenario: A title changed
- **WHEN** a translation names a recipe by a translated title in place of its title in the catalog
- **THEN** that translation is not sent

#### Scenario: A line left untranslated
- **WHEN** a translation keeps a sentence of the English reply as it was
- **THEN** that translation is not sent

#### Scenario: A recipe left out
- **WHEN** a translation of a list of 3 suggestions holds 2 recipes
- **THEN** that translation is not sent

#### Scenario: Translation unavailable
- **WHEN** the conversation is in Spanish and the translation cannot be made
- **THEN** the English reply is sent
- **AND** the conversation language is still Spanish for the next message

#### Scenario: A reply too long to translate
- **WHEN** the conversation is in Spanish and the full recipe is longer than the translation limit
- **THEN** the full recipe is sent in English

### Requirement: Reports the language of each turn
For each turn the orchestrator SHALL report the conversation language,
whether the reply was translated, and how many translation calls were made.

#### Scenario: A translated turn
- **WHEN** a list of suggestions is sent in Spanish
- **THEN** the turn reports Spanish as its language and that the reply was translated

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

## MODIFIED Requirements

### Requirement: Owns the conversation state
The orchestrator SHALL keep, for one session, the messages exchanged, the
preferences the person has stated, the recipes shown so far, the recipe
chosen and the conversation language. No other component SHALL keep
conversation state.

#### Scenario: Preference stated earlier still applies
- **WHEN** the person says they are vegetarian and, two messages later, asks for a quick lunch
- **THEN** the search that follows is restricted to vegetarian recipes

#### Scenario: New session
- **WHEN** a new session starts
- **THEN** it has no messages, preferences, shown recipes or chosen recipe
- **AND** its conversation language is English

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

### Requirement: A turn has a known maximum cost
For one message from the person, the orchestrator SHALL make at most 3 model
calls of its own and start at most one run of the search agent. In a
conversation that is not in English it MAY make up to 2 more model calls, to
translate the reply. In a conversation in English it SHALL make no
translation call.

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

### Requirement: A comparison costs less than a search
For a comparison question the orchestrator SHALL make at most 2 model calls,
not counting translation calls, and SHALL NOT start the search agent.

#### Scenario: Counting calls in a comparison turn
- **WHEN** the orchestrator answers a comparison question
- **THEN** it has made no more than 2 model calls, not counting translation calls
- **AND** it has not started the search agent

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
