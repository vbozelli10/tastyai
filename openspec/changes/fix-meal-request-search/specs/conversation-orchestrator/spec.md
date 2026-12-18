## ADDED Requirements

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
