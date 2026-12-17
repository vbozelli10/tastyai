## ADDED Requirements

### Requirement: Unknown time never meets a time limit
When the brief sets a maximum total time, the search agent SHALL NOT return a
recipe whose total time is unknown as one that meets the brief, and SHALL NOT
loosen the time limit to fit such a recipe.

#### Scenario: The model proposes a recipe with unknown time
- **WHEN** the brief sets a maximum total time of 30 minutes
- **AND** the model proposes a 20-minute recipe and a recipe with unknown time
- **THEN** the result holds the 20-minute recipe only

#### Scenario: Only recipes with unknown time were proposed
- **WHEN** the brief sets a maximum total time of 30 minutes
- **AND** every recipe the model proposes has unknown time
- **THEN** the result says nothing was found
- **AND** no loosened limit is reported

#### Scenario: No time limit in the brief
- **WHEN** the brief sets no maximum total time
- **AND** the model proposes a recipe with unknown time
- **THEN** the result holds that recipe, with its time marked unknown
