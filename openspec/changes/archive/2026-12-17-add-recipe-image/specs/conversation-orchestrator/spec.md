## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Decides what each message needs
For each message the orchestrator SHALL choose one of four actions: answer
directly, ask one clarifying question, hand a search to the recipe search
agent, or compare recipes already shown. A clarifying question SHALL hold one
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
