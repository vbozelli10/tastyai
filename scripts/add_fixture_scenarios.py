"""Append hand-written rows covering every spec scenario to tests/fixtures/raw_sample.csv.

Ids start at 9,000,001 so they never collide with real RecipeNLG rows.
"""
import csv
import json
import sys

LONG = "Combine everything in a large pot and stir well. "
ROWS = [
    # id, title, ingredients, directions, NER
    (9000001, "Two Ingredient Toast", ["1 slice bread", "1 Tbsp. butter"], ["Toast the bread, then spread with butter while it is still warm."], ["bread", "butter"]),
    (9000002, "", ["1 cup rice", "2 cups water", "1 tsp. salt", "1 Tbsp. butter"], ["Bring water to a boil, add rice and salt, cover and simmer 20 minutes."], ["rice", "water", "salt", "butter"]),
    (9000003, "Long Step Stew", ["1 lb. beef", "2 carrots", "2 potatoes", "1 onion", "2 cups beef broth", "1 tsp. salt"], [(LONG * 7)[:300]], ["beef", "carrots", "potatoes", "onion", "beef broth", "salt"]),
    (9000004, "Jewell Ball'S Chicken  ", ["1 small jar chipped beef, cut up", "4 boned chicken breasts", "1 can cream of mushroom soup", "1 carton sour cream"], ["Place chipped beef on bottom of baking dish.", "Place chicken on top of beef.", "Mix soup and cream together; pour over chicken. Bake, uncovered, at 275 for 3 hours."], ["beef", "chicken breasts", "cream of mushroom soup", "sour cream"]),
    (9000005, "Safeway Onion Skillet", ["1 small onion, cut into thin wedges Safeway 1 lb For $1.49 thru 02/09", "1 lb. ground beef", "1 cup tomato sauce"], ["Brown the beef and onion in a skillet, add the sauce and simmer 10 minutes."], ["onion", "ground beef", "tomato sauce"]),
    (9000006, "Acorn Squash With Sausage", ["2 medium acorn squash", "1 pound", "sausage", "1 small onion, finely chopped", "1/3 cup sour cream"], ["Cut squash in half and microwave 10 minutes.", "Meanwhile, cook sausage and onion until browned, stir in sour cream and fill the squash."], ["acorn squash", "sausage", "onion", "sour cream"]),
    (9000007, "Easy Stuffed Peppers", ["2-2/3 cups cooked brown rice", "1 cup sliced fresh mushrooms", "1 cup pasta sauce", "4 green peppers, tops removed, seeded"], ["Heat oven to 400F.", "Combine rice, mushrooms and pasta sauce.", "Stand peppers in 2-qt.", "baking dish.", "Fill with rice mixture; cover.", "Bake 30 to 35 min."], ["brown rice", "mushrooms", "pasta sauce", "green peppers"]),
    (9000008, "Chicken Cacciatore Macaroni", ["2 cups macaroni", "1 lb. chicken breasts", "1 jar pasta sauce", "1 green pepper"], ["Cook macaroni.", "Brown chicken in a skillet, add pepper and sauce and simmer 15 minutes; toss with macaroni."], ["macaroni", "chicken breasts", "pasta sauce", "green pepper"]),
    (9000009, "Chicken Cacciatore Macaroni", ["2 cups elbow macaroni", "1 pound chicken breasts", "1 (24 oz.) jar pasta sauce", "1 green pepper, chopped"], ["Cook the macaroni and drain.", "Brown the chicken, add pepper and sauce, simmer 15 minutes and serve over the macaroni with extra cheese on top."], ["macaroni", "chicken breasts", "pasta sauce", "green pepper"]),
    (9000010, "Chicken Cacciatore", ["4 chicken thighs", "1 can diced tomatoes", "1 green pepper", "1 onion"], ["Brown chicken, add vegetables and tomatoes, simmer 40 minutes."], ["chicken thighs", "tomatoes", "green pepper", "onion"]),
    (9000011, "Chicken Cacciatore", ["4 chicken breasts", "1 cup mushrooms", "1 cup red wine", "1 can crushed tomatoes"], ["Brown chicken, add mushrooms, wine and tomatoes and simmer 30 minutes."], ["chicken breasts", "mushrooms", "red wine", "tomatoes"]),
    (9000012, "Garden Vegetable Soup", ["4 cups chicken broth", "2 carrots, sliced", "1 zucchini, diced", "1 can diced tomatoes"], ["Bake 30 minutes the carrots until tender.", "Add everything to a pot and simmer 10 minutes."], ["chicken broth", "carrots", "zucchini", "tomatoes"]),
    (9000013, "Slow Cooker Pot Roast", ["3 lb. beef chuck roast", "4 potatoes", "3 carrots", "1 envelope onion soup mix"], ["Place everything in a slow cooker.", "Cover and cook on low for 4 hours."], ["beef chuck roast", "potatoes", "carrots", "onion soup mix"]),
    (9000014, "Party Meatballs", ["1 env. KNOX Unflavored Gelatine", "1 cup BBQ sauce", "2 lb. frozen meatballs"], ["Heat sauce and gelatine in a saucepan, add meatballs and simmer 20 minutes."], ["Unflavored Gelatine", "BBQ sauce", "meatballs"]),
    (9000015, "Six Serving Casserole", ["1 lb. ground beef", "2 cups cooked rice", "1 can corn", "1 cup shredded cheese"], ["Mix everything in a casserole dish and bake 25 minutes. Yields 6 servings."], ["ground beef", "rice", "corn", "cheese"]),
]

path = sys.argv[1]
with open(path, "a", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    for rid, title, ing, steps, ner in ROWS:
        w.writerow([rid, title, json.dumps(ing), json.dumps(steps), f"example.test/recipe/{rid}", "Fixture", json.dumps(ner)])
print("appended", len(ROWS))
