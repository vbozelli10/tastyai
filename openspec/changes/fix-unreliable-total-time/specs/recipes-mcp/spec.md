## MODIFIED Requirements

### Requirement: Search results are structured
Each recipe returned by the search tool SHALL be a set of named fields: id,
title, description, cuisine, meal type, whether the total time is known, total
time, servings, whether nutrition is known, calories, protein, carbohydrates
and fat per serving, the three diet flags, and the match score. Total time
SHALL be empty when it is not known.

#### Scenario: Reading a field
- **WHEN** the search tool returns a recipe
- **THEN** its total time can be read as a number without parsing text

#### Scenario: A recipe with unknown time
- **WHEN** the search tool returns a recipe whose total time is unknown
- **THEN** the field that says whether the time is known is false
- **AND** the total time is empty

### Requirement: Compare recipes tool
The compare tool SHALL accept between 2 and 5 recipe ids and return, for each
recipe, its title, whether its total time is known, its total time, servings,
nutrition per serving and diet flags. It SHALL also state which recipe is
fastest and which has the fewest carbohydrates and the fewest calories per
serving. A recipe with unknown time SHALL be left out of the fastest result.

#### Scenario: Two recipes
- **WHEN** the tool is called with the ids of a 20-minute recipe and a 45-minute recipe
- **THEN** both recipes are returned with their total times
- **AND** the 20-minute recipe is named as the fastest

#### Scenario: A recipe with unknown nutrition
- **WHEN** one of the recipes compared has unknown nutrition
- **THEN** its nutrition is reported as unknown
- **AND** it is left out of the fewest-carbohydrates and fewest-calories results

#### Scenario: One id is not in the catalog
- **WHEN** the tool is called with one known id and one unknown id
- **THEN** the result says which id was not found
- **AND** no comparison is returned

#### Scenario: A recipe with unknown time
- **WHEN** the tool is called with the ids of a 45-minute recipe and a recipe with unknown time
- **THEN** the second recipe's time is reported as unknown
- **AND** the 45-minute recipe is named as the fastest

#### Scenario: No recipe with a known time
- **WHEN** every recipe compared has unknown time
- **THEN** no recipe is named as the fastest
- **AND** the rest of the comparison is returned
