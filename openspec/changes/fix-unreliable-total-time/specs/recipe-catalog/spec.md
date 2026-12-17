## ADDED Requirements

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

## MODIFIED Requirements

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
