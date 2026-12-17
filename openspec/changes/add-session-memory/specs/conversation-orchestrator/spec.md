## ADDED Requirements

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

## MODIFIED Requirements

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
