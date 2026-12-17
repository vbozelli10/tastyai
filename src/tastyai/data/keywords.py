"""Keyword lists for cuisine, meal type, cooking method and diet (design D6, D10, D11, D12).

Plain lower-case terms; they are matched as whole words, case-insensitively.
"""

from __future__ import annotations

import re

import polars as pl

# ---------------------------------------------------------------- cuisine (D11)
# title terms count double; ingredient terms count once.
CUISINE_TITLE: dict[str, list[str]] = {
    "italian": [
        "italian", "tuscan", "sicilian", "lasagna", "lasagne", "spaghetti", "fettuccine", "fettucine",
        "linguine", "penne", "rigatoni", "ravioli", "tortellini", "gnocchi", "risotto", "carbonara",
        "alfredo", "marinara", "bolognese", "parmigiana", "parmigiano", "piccata",
        "marsala", "cacciatore", "scampi", "bruschetta", "focaccia", "calzone", "stromboli", "pizza",
        "minestrone", "tiramisu", "panna cotta", "biscotti", "cannoli", "frittata", "pesto",
        "caprese", "osso buco", "saltimbocca", "polenta", "antipasto", "primavera", "ziti",
        "manicotti", "arrabbiata", "puttanesca", "prosciutto", "fra diavolo", "cioppino", "pasta",
    ],
    "mexican": [
        "mexican", "tex-mex", "taco", "tacos", "burrito", "burritos", "enchilada", "enchiladas",
        "quesadilla", "quesadillas", "fajita", "fajitas", "salsa", "guacamole", "tamale", "tamales",
        "chimichanga", "nachos", "tostada", "tostadas", "mole", "pozole", "carnitas", "churro",
        "churros", "elote", "chalupa", "chilaquiles", "huevos rancheros", "taquitos", "queso",
    ],
    "chinese": [
        "chinese", "cantonese", "szechuan", "sichuan", "hunan", "stir-fry", "stir fry", "stir-fried",
        "chow mein", "lo mein", "fried rice", "kung pao", "sweet and sour", "egg roll", "egg rolls",
        "wonton", "wontons", "dim sum", "general tso", "orange chicken", "mapo", "moo shu",
        "chop suey", "egg foo young", "char siu", "hoisin",
    ],
    "japanese": [
        "japanese", "sushi", "teriyaki", "tempura", "ramen", "udon", "soba", "miso", "yakitori",
        "katsu", "gyoza", "donburi", "edamame", "matcha", "sukiyaki", "onigiri",
    ],
    "indian": [
        "indian", "curry", "tikka", "masala", "tandoori", "biryani", "dal", "dhal", "daal", "paneer",
        "samosa", "samosas", "naan", "korma", "vindaloo", "chutney", "raita", "pakora", "aloo",
        "chana", "saag", "palak", "lassi", "tadka",
    ],
    "thai": [
        "thai", "pad thai", "tom yum", "tom kha", "green curry", "red curry", "satay", "larb",
        "panang", "massaman",
    ],
    "french": [
        "french", "provencal", "bourguignon", "coq au vin", "ratatouille", "quiche", "crepe",
        "crepes", "souffle", "gratin", "au gratin", "bechamel", "cassoulet", "nicoise", "croissant",
        "croissants", "brioche", "madeleines", "creme brulee", "galette", "bouillabaisse",
        "vichyssoise", "beurre blanc", "croque",
    ],
    "greek": [
        "greek", "gyro", "gyros", "souvlaki", "moussaka", "spanakopita", "tzatziki", "baklava",
        "pastitsio", "dolmades", "mediterranean",
    ],
    "spanish": ["spanish", "paella", "gazpacho", "tapas", "patatas bravas", "sangria", "flan"],
    "middle_eastern": [
        "middle eastern", "lebanese", "moroccan", "persian", "turkish", "hummus", "falafel",
        "shawarma", "tabbouleh", "tabouli", "kebab", "kebabs", "kabob", "kabobs", "baba ganoush",
        "shakshuka", "tagine", "couscous", "fattoush",
    ],
    "american": [
        "american", "southern", "cajun", "creole", "bbq", "barbecue", "barbeque", "burger",
        "burgers", "hamburger", "meatloaf", "mac and cheese", "macaroni and cheese", "cornbread",
        "pot roast", "sloppy joe", "sloppy joes", "hot dog", "hot dogs", "buffalo", "jambalaya",
        "gumbo", "fried chicken", "chicken fried steak", "chowder", "cobbler", "grits",
        "biscuits and gravy", "pot pie", "tater tot",
    ],
}
CUISINE_INGREDIENT: dict[str, list[str]] = {
    "italian": [
        "parmesan", "parmesan cheese", "mozzarella", "ricotta", "basil", "oregano", "prosciutto",
        "pancetta", "marinara", "pasta", "italian seasoning", "pecorino", "mascarpone", "provolone",
        "italian sausage", "spaghetti sauce", "pasta sauce", "balsamic vinegar",
    ],
    "mexican": [
        "tortillas", "tortilla", "flour tortillas", "corn tortillas", "jalapeno", "jalapenos",
        "cilantro", "salsa", "chipotle", "enchilada sauce", "taco seasoning", "queso",
        "refried beans", "green chiles", "monterey jack",
    ],
    "chinese": [
        "soy sauce", "hoisin", "hoisin sauce", "oyster sauce", "sesame oil", "bok choy",
        "five spice", "rice vinegar", "water chestnuts", "bamboo shoots", "shaoxing",
    ],
    "japanese": ["miso", "mirin", "sake", "nori", "wasabi", "dashi", "teriyaki sauce"],
    "indian": [
        "garam masala", "turmeric", "cardamom", "ghee", "curry powder", "paneer", "cumin seeds",
        "fenugreek", "curry leaves", "mustard seeds",
    ],
    "thai": ["fish sauce", "coconut milk", "lemongrass", "thai basil", "galangal", "kaffir lime"],
    "french": ["dijon", "dijon mustard", "shallots", "tarragon", "gruyere", "brie", "herbes de provence", "creme fraiche"],
    "greek": ["feta", "feta cheese", "kalamata olives", "phyllo", "filo", "tzatziki"],
    "spanish": ["chorizo", "saffron", "manchego", "smoked paprika", "serrano ham"],
    "middle_eastern": ["tahini", "za'atar", "sumac", "chickpeas", "harissa", "bulgur", "pomegranate molasses"],
    "american": ["bbq sauce", "barbecue sauce", "ranch dressing", "cajun seasoning", "velveeta", "american cheese"],
}
CUISINES = list(CUISINE_TITLE)  # + "other"

# Descriptions embedded for the zero-shot part of D11.
CUISINE_PROTOTYPES: dict[str, str] = {
    "italian": "An Italian dish: pasta, pizza, risotto, parmesan, mozzarella, basil, tomato sauce.",
    "mexican": "A Mexican dish: tacos, enchiladas, tortillas, salsa, beans, chili peppers, cilantro.",
    "chinese": "A Chinese dish: stir-fry, soy sauce, ginger, garlic, rice, noodles, wok.",
    "japanese": "A Japanese dish: sushi, miso, teriyaki, ramen, rice, seaweed.",
    "indian": "An Indian dish: curry, garam masala, turmeric, lentils, naan, rice.",
    "thai": "A Thai dish: coconut milk, fish sauce, lemongrass, curry paste, peanuts, rice noodles.",
    "french": "A French dish: butter, cream, wine, shallots, gratin, quiche, pastry.",
    "greek": "A Greek or Mediterranean dish: feta, olives, lemon, oregano, olive oil, yogurt.",
    "spanish": "A Spanish dish: paella, chorizo, saffron, smoked paprika, tapas.",
    "middle_eastern": "A Middle Eastern dish: hummus, tahini, chickpeas, cumin, kebab, pita.",
    "american": "An American dish: burgers, barbecue, casseroles, meatloaf, mac and cheese, comfort food.",
}

# ---------------------------------------------------------------- meal type (D11)
# Checked in this order; the first match wins. Anchored groups only match when the
# term ends the title ("Garlic Butter" is a sauce, "Butter Chicken" is not).
MEAL_TYPE_TITLE: list[tuple[str, list[str], bool]] = [
    ("dinner", [  # savory pies and breads that would otherwise match dessert/bread terms
        "pot pie", "shepherd's pie", "shepherds pie", "cottage pie", "meat pie", "tamale pie",
        "pizza", "meatloaf", "calzone", "stromboli",
    ], False),
    ("drink", [
        "punch", "smoothie", "smoothies", "lemonade", "cocktail", "margarita", "margaritas",
        "sangria", "tea", "coffee", "latte", "milkshake", "shake", "eggnog", "cider", "martini",
        "mojito", "daiquiri", "liqueur", "spritzer", "slush", "cooler", "hot chocolate", "cocoa",
    ], True),
    ("dessert", [
        "cake", "cakes", "cookie", "cookies", "pie", "pies", "brownie", "brownies", "fudge", "candy",
        "candies", "tart", "tarts", "pudding", "cheesecake", "cupcake", "cupcakes", "frosting",
        "icing", "cobbler", "crisp", "crumble", "ice cream", "sorbet", "sherbet", "mousse",
        "truffles", "bars", "dessert", "tiramisu", "cannoli", "baklava", "toffee", "brittle",
        "meringue", "macaroons", "praline", "pralines", "parfait", "trifle", "eclairs", "donuts",
        "doughnuts", "caramel", "caramels", "chocolate", "snickerdoodles", "shortbread",
        "biscotti", "flan", "custard", "torte", "strudel", "dumplings", "creme brulee", "sweet rolls",
    ], False),
    ("breakfast", [
        "pancake", "pancakes", "waffle", "waffles", "omelet", "omelette", "french toast",
        "breakfast", "granola", "oatmeal", "porridge", "frittata", "scrambled eggs",
        "eggs benedict", "hash browns", "muffin", "muffins", "scone", "scones", "coffee cake",
        "brunch", "crepes", "huevos rancheros", "quiche",
    ], False),
    ("soup", [
        "soup", "stew", "chili", "chowder", "bisque", "gumbo", "broth", "minestrone", "gazpacho",
        "pho", "ramen", "pozole", "goulash",
    ], False),
    ("salad", ["salad", "slaw", "coleslaw"], False),
    ("sauce", [
        "sauce", "dressing", "marinade", "gravy", "glaze", "rub", "seasoning", "relish", "chutney",
        "jam", "jelly", "preserves", "pickles", "pickled", "syrup", "vinaigrette", "pesto",
        "butter", "aioli", "mayonnaise", "ketchup", "spice mix",
    ], True),
    ("bread", [
        "bread", "breads", "rolls", "biscuits", "buns", "focaccia", "cornbread", "loaf", "bagels",
        "pretzels", "naan", "tortillas", "croissants", "flatbread",
    ], True),
    ("appetizer", [
        "dip", "appetizer", "appetizers", "spread", "salsa", "guacamole", "hummus", "bruschetta",
        "crostini", "nachos", "wings", "deviled eggs", "cheese ball", "canapes", "poppers",
        "bites", "snack", "snacks", "chips", "crackers", "pinwheels", "party mix", "trail mix",
        "egg rolls", "spring rolls", "samosas", "meatballs",
    ], False),
    ("dinner", [
        "chicken", "beef", "pork", "steak", "salmon", "fish", "shrimp", "lamb", "turkey", "veal",
        "casserole", "lasagna", "spaghetti", "pasta", "curry", "stir fry", "stir-fry", "tacos",
        "burritos", "enchiladas", "roast", "meatballs", "burger", "burgers", "chops", "ribs",
        "fillet", "fillets", "tenderloin", "cacciatore", "parmesan", "parmigiana", "skillet",
        "kabobs", "kebabs", "fajitas", "stroganoff", "jambalaya", "scampi", "piccata", "marsala",
        "risotto", "noodles", "lo mein", "chow mein", "fried rice", "tilapia", "cod", "tuna",
        "sausage", "ham", "brisket", "pot roast", "sandwich", "sandwiches", "wraps", "quesadillas",
        "ravioli", "gnocchi", "alfredo", "carbonara", "bolognese", "ziti", "manicotti", "penne",
        "rigatoni", "fettuccine", "linguine", "paella", "tikka", "biryani", "teriyaki", "dinner",
        "main dish", "entree", "lasagne", "enchilada", "burrito", "quiche",
    ], False),
    ("side", [
        "potatoes", "potato", "mashed", "rice", "beans", "vegetables", "veggies", "corn",
        "green beans", "asparagus", "broccoli", "carrots", "stuffing", "squash", "cauliflower",
        "brussels sprouts", "spinach", "zucchini", "sweet potatoes", "fries", "side dish", "pilaf",
    ], False),
]
MEAL_TYPES = list(dict.fromkeys(name for name, _, _ in MEAL_TYPE_TITLE))  # + "other"

MEAL_TYPE_PROTOTYPES: dict[str, str] = {
    "dinner": "A main course for lunch or dinner with meat, fish, pasta or a hearty vegetarian main.",
    "drink": "A drink or beverage: juice, smoothie, cocktail, tea or coffee.",
    "dessert": "A sweet dessert: cake, cookies, pie, candy or ice cream.",
    "breakfast": "A breakfast dish: pancakes, eggs, oatmeal, muffins or granola.",
    "soup": "A soup or stew served in a bowl.",
    "salad": "A salad of raw or cold vegetables, greens or pasta with dressing.",
    "sauce": "A sauce, dressing, marinade, spread, jam or condiment.",
    "bread": "A baked bread, rolls, biscuits or flatbread.",
    "appetizer": "An appetizer, snack or party dip.",
    "side": "A side dish of vegetables, potatoes, rice or beans.",
}

# ---------------------------------------------------------------- pool priority (D6)
LOW_CARB_STYLE = [
    "low carb", "low-carb", "keto", "ketogenic", "paleo", "atkins", "zoodles", "zucchini noodles",
    "cauliflower rice", "lettuce wraps", "sugar free", "sugar-free", "carb free",
]
QUICK_STYLE = [
    "quick", "easy", "fast", "speedy", "simple", "weeknight", "skillet", "one-pan", "one pan",
    "one-pot", "one pot", "sheet pan", "15-minute", "20-minute", "30-minute", "15 minute",
    "20 minute", "30 minute",
]

# ---------------------------------------------------------------- cooking method (D12)
METHODS: list[tuple[str, list[str]]] = [
    ("in a slow cooker", ["slow cooker", "crock pot", "crockpot", "crock-pot"]),
    ("in a pressure cooker", ["pressure cooker", "instant pot"]),
    ("on the grill", ["grill", "grilled", "grilling"]),
    ("in the oven", ["bake", "baked", "baking", "oven", "roast", "roasted", "broil", "broiled"]),
    ("in a skillet", ["skillet", "saute", "sauté", "fry", "fried", "pan", "wok", "stir"]),
    ("on the stove", ["simmer", "boil", "saucepan", "pot", "stockpot"]),
    ("in the microwave", ["microwave"]),
]

# ---------------------------------------------------------------- cooking or waiting (fix-unreliable-total-time D5)
# Directions with one of these take time beyond the preparation. Verb forms only:
# "cooked", "baked" or "chilled" describe an ingredient ("add the cooked chicken").
COOKING_TERMS = [
    "bake", "roast", "broil", "simmer", "boil", "cook", "fry", "saute", "sauté", "grill", "preheat",
    "oven", "microwave", "steam", "toast", "melt", "heat", "scald", "poach", "braise", "sear",
    "barbecue", "slow cooker", "crock pot", "crockpot", "crock-pot", "pressure cooker", "instant pot",
    "degrees",
]
WAITING_TERMS = [
    "chill", "refrigerate", "freeze", "marinate", "soak", "let rise", "let stand", "let sit", "let rest",
    "let cool", "let set", "let it rise", "let it stand", "let it sit", "let it rest", "let it cool",
    "let it set", "until set", "until firm",
]
# Cookware, and cooking as a noun: "pour into a greased pan" is followed by baking or chilling.
COOKWARE_TERMS = [
    "pan", "skillet", "saucepan", "pot", "casserole", "wok", "griddle", "broiler", "stove",
    "cooking", "baking", "boiling", "frying",
]
# "brown" is a cooking step, except before one of these ("brown sugar").
BROWN_INGREDIENTS = ["sugar", "sugars", "rice", "bread", "gravy", "mustard"]

# ---------------------------------------------------------------- diet flags (D10)
MEAT_TERMS = [
    "chicken", "beef", "pork", "bacon", "ham", "sausage", "sausages", "turkey", "lamb", "veal",
    "steak", "ground meat", "meat", "meatballs", "pepperoni", "salami", "prosciutto", "pancetta",
    "chorizo", "hot dog", "hot dogs", "frankfurters", "bologna", "venison", "duck", "goose",
    "rabbit", "bison", "brisket", "ribs", "jerky", "gelatin", "gelatine", "lard", "suet",
    "fish", "salmon", "tuna", "cod", "tilapia", "halibut", "trout", "anchovy", "anchovies",
    "sardines", "shrimp", "prawns", "crab", "lobster", "scallops", "clams", "mussels", "oysters",
    "squid", "calamari", "octopus", "catfish", "mahi", "swordfish", "snapper", "haddock",
    "seafood", "worcestershire", "fish sauce", "oyster sauce", "bouillon", "broth", "stock",
    "consomme", "drippings", "pepperoni", "spam", "giblets", "liver",
]
# Broth or stock is vegetarian only when explicitly vegetable-based.
VEGETARIAN_BROTH = ["vegetable broth", "vegetable stock", "veggie broth", "vegetable bouillon", "mushroom broth"]

DAIRY_TERMS = [
    "milk", "butter", "cheese", "cream", "yogurt", "yoghurt", "buttermilk", "ghee", "whey",
    "casein", "half-and-half", "half and half", "sour cream", "cream cheese", "parmesan",
    "mozzarella", "cheddar", "ricotta", "feta", "provolone", "mascarpone", "gruyere", "brie",
    "custard", "ice cream", "evaporated milk", "condensed milk", "margarine", "velveeta", "queso",
    "kefir", "creme fraiche", "whipped topping", "cool whip",
]
DAIRY_FREE_SUBSTITUTES = [
    "almond milk", "soy milk", "oat milk", "coconut milk", "rice milk", "cashew milk",
    "coconut cream", "dairy-free", "dairy free", "vegan butter", "vegan cheese", "non-dairy",
    "nondairy", "peanut butter", "almond butter", "cashew butter", "apple butter", "cocoa butter",
    "coconut butter", "cream of tartar", "sunflower butter", "nut butter", "butternut",
    "butter beans", "buttercup", "cream of coconut",
]


# ---------------------------------------------------------------- helpers


def word_regex(terms: list[str]) -> str:
    """Case-insensitive whole-word regex for polars (Rust regex syntax)."""
    alternatives = "|".join(re.escape(t) for t in sorted(set(terms), key=len, reverse=True))
    return rf"(?i)\b(?:{alternatives})\b"


def py_word_regex(terms: list[str]) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(t) for t in sorted(set(terms), key=len, reverse=True))
    return re.compile(rf"\b(?:{alternatives})\b", re.IGNORECASE)


# Phrases that contain a cuisine keyword but do not point to that cuisine.
NOT_A_CUISINE = [
    "spaghetti squash", "french fries", "french fry", "french fried", "french toast", "french dressing",
    "french bread", "french vanilla", "greek yogurt", "greek yoghurt", "fruit pizza", "dessert pizza",
    "cookie pizza", "apple pizza", "candy pizza", "brownie pizza", "chocolate pizza",
]


def keyword_cuisine_scores(title: pl.Expr, ingredients_text: pl.Expr) -> list[pl.Expr]:
    """One score column per cuisine: 2 per title hit + 1 per ingredient hit."""
    title = title.str.replace_all(word_regex(NOT_A_CUISINE), " ")
    ingredients_text = ingredients_text.str.replace_all(word_regex(NOT_A_CUISINE), " ")
    return [
        (
            title.str.count_matches(word_regex(CUISINE_TITLE[c])) * 2
            + ingredients_text.str.count_matches(word_regex(CUISINE_INGREDIENT.get(c, ["\x00"])))
        ).alias(f"kw_{c}")
        for c in CUISINES
    ]


def keyword_cuisine_expr(min_score: int = 2) -> pl.Expr:
    """Best keyword cuisine, or "other" when no cuisine reaches `min_score`."""
    best = pl.lit("other")
    best_score = pl.lit(min_score - 1)
    for c in CUISINES:  # first cuisine wins ties (list order)
        score = pl.col(f"kw_{c}")
        best = pl.when(score > best_score).then(pl.lit(c)).otherwise(best)
        best_score = pl.when(score > best_score).then(score).otherwise(best_score)
    return best


# "Pork Tenderloin With Pineapple Chutney" is a pork dish: what follows "with" is a side or topping.
_TITLE_TAIL = r"(?i)\s+(?:with|over|on|served|topped|in)\s.*$"


def dish_part(title: pl.Expr) -> pl.Expr:
    """The part of the title that names the dish (before "with", "over", "served", ...)."""
    return title.str.replace(_TITLE_TAIL, "")


def keyword_meal_type_expr(title: pl.Expr) -> pl.Expr:
    title = dish_part(title)
    expr = pl.lit("other")
    for name, terms, anchored in reversed(MEAL_TYPE_TITLE):
        pattern = word_regex(terms) + (r"s?\W*$" if anchored else "")
        expr = pl.when(title.str.contains(pattern)).then(pl.lit(name)).otherwise(expr)
    return expr
