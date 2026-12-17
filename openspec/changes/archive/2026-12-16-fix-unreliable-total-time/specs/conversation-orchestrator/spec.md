## ADDED Requirements

### Requirement: Says when a recipe's time is not known
The orchestrator SHALL state "time not stated" for a recipe whose total time
is unknown, wherever a reply would give its time, and SHALL NOT give a number
of minutes for it.

#### Scenario: A suggestion with unknown time
- **WHEN** a suggested recipe has unknown time
- **THEN** its line in the reply says "time not stated"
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
