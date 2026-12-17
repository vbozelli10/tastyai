# session-memory Specification

## Purpose

Defines what the assistant keeps about a person between sessions: which
values are stored and which are not, how people are told apart, how much is
kept, how it is forgotten, and what happens when it cannot be read or
written.

## Requirements

### Requirement: Remembers a person between sessions
For each person the system SHALL keep, after the session has ended: the diet
restrictions (low-carb, vegetarian, dairy-free), the ingredients to avoid,
the language of the conversation, the recipes chosen and a short record of
each session. What was saved in one session SHALL be readable in a later
one, also after the program has been stopped and started again.

#### Scenario: Restrictions and ingredients to avoid
- **WHEN** vegetarian and the ingredient "mushrooms" are saved for the person "ana", and the program is started again
- **THEN** reading the memory of "ana" gives vegetarian and "mushrooms"

#### Scenario: The language
- **WHEN** the language Spanish is saved for a person
- **THEN** reading their memory gives Spanish

#### Scenario: A recipe chosen
- **WHEN** the recipe "Quick And Easy Chicken Parmesan" is saved as chosen on 2026-12-17
- **THEN** reading the memory gives that recipe with its id, its title and that date

#### Scenario: A session
- **WHEN** a session that looked for "low-carb Italian dinner" on 2026-12-17 is saved
- **THEN** reading the memory gives a session of that date with those words

#### Scenario: A person with nothing saved
- **WHEN** the memory of a person who never had a session is read
- **THEN** it holds no restriction, no ingredient to avoid, no language, no recipe and no session

### Requirement: Keeps only the values it names
The system SHALL store nothing but the values of the requirement above. It
SHALL NOT store the messages of a conversation, the limits of time,
carbohydrates or calories, or the recipes that were suggested and not
chosen.

#### Scenario: No message is stored
- **WHEN** a session in which the person wrote "I'm vegetarian and I hate mushrooms, my doctor says so" is saved
- **THEN** the stored data holds vegetarian and "mushrooms"
- **AND** it holds none of the other words of that message

#### Scenario: A time limit is not stored
- **WHEN** a session with a limit of 30 minutes and the vegetarian restriction is saved
- **THEN** reading the memory gives vegetarian and no limit

#### Scenario: A recipe that was only suggested
- **WHEN** a session showed three recipes and the person chose one
- **THEN** the memory holds the one chosen and not the other two

### Requirement: Saving and reading use no model
The system SHALL save and read the memory in code, from values it is given.
It SHALL make no model call to write, read, summarize or search the memory.

#### Scenario: Saving without a model
- **WHEN** a session is saved and read again
- **THEN** no model call has been made

### Requirement: Each person has their own memory
The memory SHALL be kept per person, by a name. A name SHALL be made of
letters, digits, hyphens and underscores, at most 40 characters, and SHALL
be read without regard to upper and lower case. Any other name SHALL be
refused with a message that says what a name may hold.

#### Scenario: Two people
- **WHEN** vegetarian is saved for "ana" and nothing for "bruno"
- **THEN** the memory of "bruno" holds no restriction

#### Scenario: Upper and lower case
- **WHEN** vegetarian is saved for "Ana"
- **THEN** the memory of "ana" holds vegetarian

#### Scenario: A name that is not accepted
- **WHEN** the name "../ana" is given
- **THEN** it is refused with a message that says what a name may hold
- **AND** nothing is read or written

### Requirement: Memory holds the latest values
Saving SHALL replace what was stored for the restrictions, the ingredients
to avoid and the language. A value that is no longer true SHALL NOT stay in
the memory.

#### Scenario: A restriction is dropped
- **WHEN** vegetarian was saved for a person and a later save says they are not vegetarian
- **THEN** reading their memory gives no vegetarian restriction

#### Scenario: An ingredient is no longer avoided
- **WHEN** "mushrooms" and "olives" were saved and a later save holds only "olives"
- **THEN** reading the memory gives "olives" and not "mushrooms"

#### Scenario: The same recipe chosen again
- **WHEN** a recipe chosen on 2026-12-10 is chosen again on 2026-12-17
- **THEN** the memory holds that recipe once, with the date 2026-12-17

### Requirement: Memory has a fixed maximum size
For one person the system SHALL keep at most the 10 most recently chosen
recipes, the 5 most recent sessions and 20 ingredients to avoid. The words
kept about a session SHALL be at most 80 characters, on one line.

#### Scenario: The eleventh recipe
- **WHEN** a person who has 10 chosen recipes in memory chooses another
- **THEN** the memory holds 10 recipes
- **AND** the one chosen longest ago is no longer among them

#### Scenario: The sixth session
- **WHEN** a person who has 5 sessions in memory has another one
- **THEN** the memory holds the 5 most recent sessions

#### Scenario: A long description of a session
- **WHEN** a session is saved with a description of 200 characters on two lines
- **THEN** the description stored has at most 80 characters and no line break

#### Scenario: Recipes in order
- **WHEN** a person chose a soup on 2026-12-15 and a pasta on 2026-12-17
- **THEN** reading the memory gives the pasta first

### Requirement: A session is recorded only when it found or chose something
The system SHALL record a session once a search has been made in it or a
recipe has been chosen. A session with neither SHALL leave no session
record.

#### Scenario: A session with only a greeting
- **WHEN** a session in which the person only wrote "hello" is saved
- **THEN** the memory holds no record of that session

#### Scenario: A session that searched
- **WHEN** a session in which a search for "quick pasta dinner" was made is saved
- **THEN** the memory holds a record of that session with those words

#### Scenario: Saved several times
- **WHEN** the same session is saved after each of its 4 turns
- **THEN** the memory holds one record of that session

### Requirement: Forgets a person on request
The system SHALL delete everything stored for a person when asked to. It
SHALL NOT change what is stored for anyone else.

#### Scenario: Forgetting
- **WHEN** the memory of "ana" holds restrictions, recipes and sessions and it is forgotten
- **THEN** reading the memory of "ana" gives what a person with nothing saved has

#### Scenario: Another person is untouched
- **WHEN** the memory of "ana" is forgotten
- **THEN** the memory of "bruno" is as it was

#### Scenario: Nothing to forget
- **WHEN** the memory of a person with nothing saved is forgotten
- **THEN** it succeeds and nothing is stored for them

### Requirement: What was saved survives a sudden stop
Each save SHALL be complete or not happen at all. After a save has
returned, its values SHALL be readable even when the program is stopped
without warning.

#### Scenario: The program is stopped between two saves
- **WHEN** two saves have returned and the program is stopped before the third
- **THEN** reading the memory gives the values of the second save

#### Scenario: A save that fails half way
- **WHEN** a save that writes restrictions and a chosen recipe fails after the restrictions
- **THEN** reading the memory gives what was stored before that save

### Requirement: A failure gives a result, not an error
Reading, saving and forgetting SHALL NOT raise an error to the conversation.
When the memory cannot be read, the result SHALL be an empty memory with the
reason. When it cannot be written, the result SHALL say so with the reason.
The system SHALL NOT delete or overwrite a memory file it cannot read.

#### Scenario: A file that cannot be read
- **WHEN** the memory file holds data that is not a memory
- **THEN** reading gives an empty memory and the reason
- **AND** the file is left as it was

#### Scenario: A file from a newer version
- **WHEN** the memory file was written by a newer version of the program
- **THEN** reading gives an empty memory and the reason
- **AND** saving reports that nothing was saved
- **AND** the file is left as it was

#### Scenario: A folder that cannot be written
- **WHEN** the folder of the memory file cannot be written
- **THEN** saving reports that nothing was saved, with the reason

#### Scenario: Another program holds the file
- **WHEN** another program has locked the memory file for longer than 2 seconds
- **THEN** saving reports that nothing was saved, with the reason
- **AND** it has returned within 3 seconds

### Requirement: Memory stays on the machine
The memory SHALL be one file under the data folder, and SHALL NOT be part of
the repository. Reading and saving SHALL make no request to another machine.

#### Scenario: The file is not in the repository
- **WHEN** a session has been saved
- **THEN** the memory file is under the data folder
- **AND** git ignores it

#### Scenario: First use
- **WHEN** a session is saved and no memory file exists yet
- **THEN** the file and its folder are created
