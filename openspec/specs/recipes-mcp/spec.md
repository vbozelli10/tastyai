# recipes-mcp Specification

## Purpose

Defines the recipe tools that agents call through the recipes MCP server: what
each tool accepts, what it returns, and how it reports problems.

## Requirements

### Requirement: Three recipe tools
The recipes MCP server SHALL offer exactly three tools: search recipes, get a
recipe, and compare recipes. Each tool and each of its inputs SHALL have a
plain-language description.

#### Scenario: Listing the tools
- **WHEN** a client asks the server for its tools
- **THEN** it receives the three tools
- **AND** each tool has a description
- **AND** each input of each tool has a description

### Requirement: Search recipes tool
The search tool SHALL accept a text query, optional limits on total time,
carbohydrates per serving and calories per serving, optional diet flags
(low-carb, vegetarian, dairy-free) and an optional result limit. It SHALL return
recipes ranked by how closely they match the query, all of them meeting every
limit and flag given.

#### Scenario: Query with a time limit and a diet flag
- **WHEN** the tool is called with the query "low-carb Italian dinner", a maximum total time of 30 minutes and the low-carb flag
- **THEN** every recipe returned has a total time of 30 minutes or less
- **AND** every recipe returned is flagged low-carb

#### Scenario: Query in Spanish
- **WHEN** the tool is called with the query "cena italiana baja en carbohidratos"
- **THEN** at least 3 of the top 5 recipes have cuisine Italian

#### Scenario: Default number of results
- **WHEN** the tool is called without a result limit and more than 10 recipes match
- **THEN** exactly 10 recipes are returned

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

### Requirement: No matching recipes is not an error
The search tool SHALL return an empty list of recipes, not an error, when no
recipe meets the limits and flags given.

#### Scenario: Impossible limits
- **WHEN** the tool is called with the low-carb flag and a maximum total time of 1 minute
- **THEN** the result is an empty list
- **AND** the result is not marked as an error

### Requirement: Get a recipe tool
The get tool SHALL accept one recipe id and return the complete catalog record
for it, including the ingredients, the directions and the source link.

#### Scenario: Known id
- **WHEN** the tool is called with the id of a recipe returned by a search
- **THEN** the result includes that recipe's ingredients, directions and source link

#### Scenario: Unknown id
- **WHEN** the tool is called with an id that is not in the catalog
- **THEN** the result says the recipe was not found and names the id
- **AND** the server keeps running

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

### Requirement: Inputs outside the allowed range are rejected
The server SHALL reject a call whose inputs are outside the allowed range, with
a message that names the input and its allowed range, and SHALL keep running.
The result limit is between 1 and 25. Limits on time, carbohydrates and
calories are greater than zero. The query is not empty.

#### Scenario: Result limit too high
- **WHEN** the search tool is called with a result limit of 500
- **THEN** the call is rejected with a message that names the result limit and its allowed range

#### Scenario: Empty query
- **WHEN** the search tool is called with an empty query
- **THEN** the call is rejected with a message that says the query is required

#### Scenario: Only one recipe to compare
- **WHEN** the compare tool is called with a single recipe id
- **THEN** the call is rejected with a message that says between 2 and 5 ids are needed

#### Scenario: The server survives a bad call
- **WHEN** a rejected call is followed by a valid search
- **THEN** the valid search returns recipes

### Requirement: Fails clearly without a search index
The server SHALL refuse to start when the search index has not been built, with
a message that names the command that builds it.

#### Scenario: Index missing
- **WHEN** the server is started and the search index does not exist
- **THEN** it exits with a message that tells the user to run the data pipeline

### Requirement: Search is fast enough for an agent loop
After startup, the search tool SHALL answer with a median time under 500
milliseconds.

#### Scenario: Twenty searches
- **WHEN** 20 different searches are run after the server has started
- **THEN** the median time to answer is under 500 milliseconds
