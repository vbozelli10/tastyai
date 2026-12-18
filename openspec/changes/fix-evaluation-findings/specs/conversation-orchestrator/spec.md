# Spec Delta

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: Suggests two or three recipes
**Reason**: The person can now ask for a number of recipes, from 1 to 5, so a
search can suggest more than 3. Replaced by "Suggests the number of recipes
asked for".
**Migration**: None. With no number asked for, 3 recipes are suggested, as
before.

## ADDED Requirements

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
