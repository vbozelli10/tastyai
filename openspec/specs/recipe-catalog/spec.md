# recipe-catalog Specification

## Purpose

Defines which recipes from the raw dataset make it into TastyAI's catalog, how
their text is cleaned, and which fields every catalog recipe is guaranteed to have.

## Requirements

### Requirement: Exclude incomplete recipes
The pipeline SHALL exclude any recipe with an empty title, fewer than 3
ingredients, or fewer than 50 characters of directions in total.

#### Scenario: Too few ingredients
- **WHEN** a raw recipe lists 2 ingredients
- **THEN** it is not in the catalog

#### Scenario: Empty title
- **WHEN** a raw recipe has no title
- **THEN** it is not in the catalog

#### Scenario: Single long step is kept
- **WHEN** a raw recipe has 6 ingredients and one direction step of 300 characters
- **THEN** it is in the catalog

### Requirement: Clean recipe titles
The pipeline SHALL trim surrounding whitespace from titles and fix capitalization
errors, without changing the words.

#### Scenario: Stray spaces and broken capitalization
- **WHEN** the raw title is "Jewell Ball'S Chicken  "
- **THEN** the catalog title is "Jewell Ball's Chicken"

### Requirement: Remove store advertising from ingredients
The pipeline SHALL remove store promotion text from ingredient lines.

#### Scenario: Price promotion inside an ingredient
- **WHEN** an ingredient reads "1 small onion, cut into thin wedges Safeway 1 lb For $1.49 thru 02/09"
- **THEN** the catalog ingredient reads "1 small onion, cut into thin wedges"

### Requirement: Rejoin split ingredient lines
The pipeline SHALL merge an ingredient line that holds only a quantity with the
line that follows it.

#### Scenario: Quantity separated from its ingredient
- **WHEN** consecutive raw ingredients are "1 pound" and "sausage"
- **THEN** the catalog has one ingredient "1 pound sausage"

### Requirement: Rejoin split direction steps
The pipeline SHALL merge a direction step that ends mid-sentence with the step
that follows it.

#### Scenario: Step cut after an abbreviation
- **WHEN** consecutive raw steps are "Stand peppers in 2-qt." and "baking dish."
- **THEN** the catalog has one step "Stand peppers in 2-qt. baking dish."

### Requirement: Remove duplicate recipes
The pipeline SHALL keep only one recipe among recipes that have the same
normalized title and the same set of ingredient names.

#### Scenario: Same recipe from two websites
- **WHEN** two raw recipes are titled "Chicken Cacciatore Macaroni" and have the same ingredient names
- **THEN** the catalog contains exactly one of them

#### Scenario: Same title, different recipe
- **WHEN** two raw recipes share a title but have different ingredient names
- **THEN** the catalog contains both

### Requirement: Guaranteed recipe fields
Every catalog recipe SHALL have an id, title, ingredient list, direction steps,
source link, servings, cuisine, meal type, diet flags, a short description,
estimated total time in minutes or an explicit "unknown" marker for time, and
nutrition per serving or an explicit "unknown" marker for nutrition.

#### Scenario: Any catalog recipe
- **WHEN** any recipe is read from the catalog
- **THEN** every listed field is present and not empty
- **AND** nutrition holds calories, protein, carbohydrates and fat per serving, or is marked unknown

#### Scenario: Time is a number or unknown
- **WHEN** any recipe is read from the catalog
- **THEN** it says whether its total time is known
- **AND** it has a total time in minutes exactly when the time is known

### Requirement: Estimate total time from the directions
The pipeline SHALL estimate total time as at least the sum of the cooking
durations stated in the directions. It SHALL read a duration written with
digits, with a number word, with "a" or "an", with a fraction, as a range, in
hours, minutes or seconds, and one whose digits were typed as letters.

#### Scenario: Several stated durations
- **WHEN** the directions say "bake 30 minutes" and "simmer 10 minutes"
- **THEN** the estimated total time is 40 minutes or more

#### Scenario: Duration in hours
- **WHEN** the directions say "cook on low for 4 hours"
- **THEN** the estimated total time is 240 minutes or more

#### Scenario: Duration without a digit
- **WHEN** the directions say "bake at 350 degrees for an hour"
- **THEN** the estimated total time is 60 minutes or more

#### Scenario: A word between the number and the unit
- **WHEN** the directions say "bake 30 minutes" and "uncover and bake 15 more minutes"
- **THEN** the estimated total time is 45 minutes or more

#### Scenario: A digit typed as a letter
- **WHEN** the directions say "Cook at least l0 hours"
- **THEN** the estimated total time is 600 minutes or more

#### Scenario: A fraction that lost its space
- **WHEN** the directions say "simmer for about 11/2 hours"
- **THEN** the estimated total time is 90 minutes or more
- **AND** it is less than 120 minutes

#### Scenario: A few minutes
- **WHEN** the directions say "saute the onion for a few minutes"
- **THEN** the recipe's total time is known

#### Scenario: Days are not cooking time
- **WHEN** the directions say "bake 20 minutes" and "keeps for up to 3 days"
- **THEN** the estimated total time is less than 60 minutes

### Requirement: Mark nutrition unknown when coverage is too low
The pipeline SHALL mark nutrition as unknown when fewer than 70% of a recipe's
ingredients can be matched to nutrition reference data.

#### Scenario: Most ingredients unmatched
- **WHEN** only 2 of a recipe's 6 ingredients can be matched
- **THEN** the recipe's nutrition is marked unknown

### Requirement: Low-carb flag
The pipeline SHALL flag a recipe as low-carb only when its nutrition is known
and it has 20 g of carbohydrates or less per serving.

#### Scenario: Under the threshold
- **WHEN** a recipe has 12 g of carbohydrates per serving
- **THEN** it is flagged low-carb

#### Scenario: Over the threshold
- **WHEN** a recipe has 45 g of carbohydrates per serving
- **THEN** it is not flagged low-carb

#### Scenario: Nutrition unknown
- **WHEN** a recipe's nutrition is marked unknown
- **THEN** it is not flagged low-carb

### Requirement: Vegetarian flag
The pipeline SHALL NOT flag a recipe as vegetarian if any ingredient is meat,
poultry, fish, seafood, or a broth or stock made from them.

#### Scenario: Meat-based broth
- **WHEN** a vegetable soup lists "chicken broth"
- **THEN** it is not flagged vegetarian

### Requirement: Catalog covers the demo scenario
The catalog SHALL contain at least 20 Italian dinner recipes flagged low-carb,
at least 5 of which take 30 minutes or less.

#### Scenario: Demo coverage check
- **WHEN** the catalog is built
- **THEN** it contains at least 20 Italian, dinner, low-carb recipes
- **AND** at least 5 of them have an estimated total time of 30 minutes or less

### Requirement: Same output on every run
The pipeline SHALL produce an identical catalog when run twice on the same input.

#### Scenario: Re-run
- **WHEN** the pipeline runs twice on the same raw file
- **THEN** both catalogs contain the same recipes with the same field values

### Requirement: Data-quality report
The pipeline SHALL produce a report with the number of recipes remaining after
each step and the share of recipes with each field calculated rather than unknown.

#### Scenario: Report after a run
- **WHEN** the pipeline finishes
- **THEN** a report lists the recipe count after reading, filtering, deduplication and subset selection
- **AND** it lists the percentage of recipes with known nutrition

#### Scenario: Share of known time
- **WHEN** the pipeline finishes
- **THEN** the report lists the percentage of recipes with a known total time
- **AND** it lists how many recipes have unknown time for each reason

### Requirement: Mark total time unknown when it cannot be read
The pipeline SHALL mark a recipe's total time as unknown, and give no number
for it, when the directions cook or wait but no duration can be read from
them, when they give a duration without an amount, or when the recipe is a
main dish and its directions cook nothing.

#### Scenario: Cooking with no duration
- **WHEN** the directions say "Layer the noodles and the sauce. Bake until bubbly."
- **THEN** the recipe's total time is marked unknown

#### Scenario: Waiting with no duration
- **WHEN** the directions say "Mix all ingredients. Chill before serving."
- **THEN** the recipe's total time is marked unknown

#### Scenario: Duration without an amount
- **WHEN** the directions say "Brown the beef for 5 minutes. Simmer several hours."
- **THEN** the recipe's total time is marked unknown

#### Scenario: Nothing to cook
- **WHEN** the directions say "Mix all ingredients together and serve."
- **THEN** the recipe's total time is known
- **AND** it is 30 minutes or less

#### Scenario: An ingredient that was cooked before
- **WHEN** the directions say "Mix the cooked chicken with the brown sugar and the mayonnaise."
- **THEN** the recipe's total time is known

#### Scenario: Cookware with no duration
- **WHEN** the directions say "Beat the eggs. Mix in the cheese and pour into a greased 9x13-inch pan."
- **THEN** the recipe's total time is marked unknown

#### Scenario: A main dish with nothing to cook
- **WHEN** a recipe labeled as a dinner has the directions "Beat 2 eggs and mix into cottage cheese. Set aside."
- **THEN** the recipe's total time is marked unknown

#### Scenario: A salad with nothing to cook
- **WHEN** a recipe labeled as a salad has the directions "Combine all ingredients and toss with the dressing."
- **THEN** the recipe's total time is known
