# recipe-search Specification

## Purpose

Lets other parts of the system find catalog recipes by meaning, in any supported
language, while enforcing hard limits on time, nutrition and diet.

## Requirements

### Requirement: Search by meaning
Recipe search SHALL rank recipes by how closely they match the meaning of a
free-text query.

#### Scenario: English query
- **WHEN** the query is "low-carb Italian dinner"
- **THEN** at least 3 of the top 5 results have cuisine Italian

#### Scenario: Spanish query against an English catalog
- **WHEN** the query is "cena italiana baja en carbohidratos"
- **THEN** at least 3 of the top 5 results have cuisine Italian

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

### Requirement: No matching recipes
Recipe search SHALL return an empty result, not an error, when no recipe meets
the filters.

#### Scenario: Impossible filters
- **WHEN** a search requires low-carb and a maximum total time of 1 minute
- **THEN** the result is an empty list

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

### Requirement: Result limit
Recipe search SHALL return no more results than requested, and 10 when no limit
is given.

#### Scenario: Limit of 3
- **WHEN** a search requests 3 results and more than 3 recipes match
- **THEN** exactly 3 results are returned

### Requirement: Get a recipe by id
Recipe search SHALL return the complete catalog record for a known id, and a
not-found result for an unknown id.

#### Scenario: Unknown id
- **WHEN** a recipe is requested with an id that is not in the catalog
- **THEN** a not-found result is returned
