## MODIFIED Requirements

### Requirement: Hard filters are always respected
Recipe search SHALL return only recipes that meet every filter given, whatever
the query text. A recipe whose total time is unknown SHALL NOT meet a maximum
total time.

#### Scenario: Maximum time
- **WHEN** a search sets a maximum total time of 30 minutes
- **THEN** every result has an estimated total time of 30 minutes or less

#### Scenario: Diet flag
- **WHEN** a search requires low-carb
- **THEN** every result is flagged low-carb

#### Scenario: Unknown time and a time limit
- **WHEN** a search sets a maximum total time and the best match for the query has unknown time
- **THEN** that recipe is not in the results
- **AND** every result has a known total time

#### Scenario: Unknown time and no time limit
- **WHEN** a search sets no maximum total time and the best match for the query has unknown time
- **THEN** that recipe is in the results

### Requirement: Results support comparison
Each search result SHALL include the recipe id, title, match score, whether
the total time is known, the estimated total time when it is, servings,
nutrition per serving and diet flags.

#### Scenario: Comparing two results
- **WHEN** a search returns two recipes
- **THEN** their total times and carbohydrates per serving can be compared without another lookup

#### Scenario: A result with unknown time
- **WHEN** a search returns a recipe whose total time is unknown
- **THEN** the result says the time is unknown
- **AND** it gives no number of minutes for it
