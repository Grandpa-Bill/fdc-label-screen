"""Run:  python -m pytest tests   (or just:  python tests/test_screens.py)

Two kinds of test:
  1. Hand-checked cases: each expectation was worked out by a person from the rule text.
  2. Regression fixtures: 30 real FDC records (public domain) with the results the current rules give.
     If a rule change moves one of these, check the product by hand before updating the fixture.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import fdc_upf as F            # noqa: E402
import label_screens as L      # noqa: E402

CASES = [  # (ingredients, field, expected)
    ("CORN SYRUP, SUGAR, GELATIN, ARTIFICIAL FLAVOR, BLUE 1", "upf_as_written", "UPF"),        # (a) certified colour
    ("WATER, SUCRALOSE, CITRIC ACID", "upf_as_written", "UPF"),                                # (a) nonnutritive sweetener
    ("TOMATOES, WATER, SALT, POTASSIUM SORBATE (TO PRESERVE FRESHNESS)", "upf_as_written", "UPF"),  # (b) preservative
    ("BROWN RICE.", "upf_as_written", "not UPF"),                                              # single ingredient
    ("DURUM WHEAT SEMOLINA, WATER, DEHYDRATED SPINACH", "upf_as_written", "not UPF"),          # nothing in (b)
    ("TOMATOES, OLIVE OIL, NATURAL FLAVOR", "upf_as_written", "UPF"),                          # natural flavour counts as written
    ("TOMATOES, OLIVE OIL, NATURAL FLAVOR", "upf_with_carveouts", "not UPF"),                  # ...but not with the carve-out
    ("CORN SYRUP, MODIFIED CORNSTARCH, TETRASODIUM PYROPHOSPHATE", "test_b", None),            # see below
]


def test_hand_checked_upf():
    for ing, field, want in CASES:
        r = F.classify(ing)
        if want is None:
            assert "modified starch" in r["test_b"] and "PYROPHOSPHATE" in r["test_b"], r
        else:
            assert r[field] == want, (ing, field, r[field])


def test_plain_yogurt_carveout():
    food = {"foodCategory": "Yogurt", "description": "PLAIN WHOLE MILK YOGURT", "foodNutrients": []}
    r = F.classify("ORGANIC MILK, ORGANIC NONFAT DRY MILK, PECTIN, CULTURES.", "Yogurt", "PLAIN WHOLE MILK YOGURT", food)
    assert r["upf_as_written"] == "UPF" and r["upf_all_carveouts"] == "not UPF", r


def test_whole_grain_not_blueberries():
    assert F.classify("WHOLE WHEAT DURUM FLOUR.")["carve_category"].startswith("whole grain")
    assert F.classify("WHOLE WILD BLUEBERRIES")["carve_category"] == ""


def test_label_screens():
    assert L.gluten("WATER, WHEAT FLOUR, SALT")[0] == "no"
    assert L.gluten("GLUTEN-FREE OATS, SUGAR")[0] == "eligible (unverified)"
    assert L.gluten("OATS, HONEY")[0] == "check"
    assert L.vegan("PORK, SALT")[0] == "no"
    assert L.vegan("TOASTED MEALWORMS, COCONUT")[0] == "no"
    assert L.vegan("COCONUT MILK, WATER")[0] == "eligible (unverified)"
    assert L.kosher("BEEF, CHEESE")[0] == "no"
    assert L.kosher("SHRIMP, RICE")[0] == "no"
    assert L.kosher("GRAPE POMACE, WATER")[0] == "check"
    assert L.kosher("CREAM OF TARTAR, BAKING SODA")[0] == "check"
    assert L.halal("WATER, RED WINE VINEGAR, SALT")[0] == "eligible (unverified)"
    assert L.halal("BEEF, BOURBON WHISKEY, SALT")[0] == "no"
    assert L.halal("CHICKEN, WATER, SALT")[0] == "check"


def test_fop_levels():
    def food(na, sug, sat, serv, unit="g"):
        return {"servingSize": serv, "servingSizeUnit": unit, "ingredients": "SUGAR",
                "foodNutrients": [{"nutrientId": 1093, "value": na}, {"nutrientId": 1235, "value": sug},
                                  {"nutrientId": 1258, "value": sat}]}
    # gravy mix: 14,000 mg sodium / 100 g x 3.5 g = 490 mg = 21% DV -> High
    assert L.fop(food(14000, 28.6, 0, 3.5), F.nutrient)[0] == "High: sodium"
    # pudding mix: 68.2 g added sugar / 100 g x 22 g = 15 g = 30% DV -> High
    assert L.fop(food(818, 68.2, 0, 22), F.nutrient)[0] == "High: added sugars"
    # cheese: 17.9 g sat fat / 100 g x 28 g = 5.0 g = 25% DV -> High
    assert L.fop(food(196, 0, 17.9, 28, "GRM"), F.nutrient)[0] == "High: saturated fat"
    assert L.fop({"servingSize": 1, "servingSizeUnit": "ONZ"}, F.nutrient)[0] == "not checked"


def test_regression_fixtures():
    fx = json.load(open(os.path.join(HERE, "fixtures.json")))
    rows = F.rows_for([f["record"] for f in fx])
    bad = []
    for f, r in zip(fx, rows):
        for k, v in f["expected"].items():
            if r.get(k) != v:
                bad.append((f["record"]["description"][:40], k, v, r.get(k)))
    assert not bad, bad


def test_dev_list_conversion(tmp_path=None):
    import csv, tempfile, dev_skus as D
    d = tmp_path or tempfile.mkdtemp()
    path = os.path.join(str(d), "dev.csv")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["SKU", "Product Name", "Ingredients", "Serving Size", "Unit", "Basis", "Sodium (mg)", "Added Sugars (g)"])
        w.writerow(["A1", "Sauce", "TOMATOES, SUGAR, POTASSIUM SORBATE", 50, "g", "per serving", 460, 10])
        w.writerow(["A2", "Mix", "SALT, MALTODEXTRIN", "", "", "per 100 g", 14000, ""])
        w.writerow(["A3", "Bad", "SALT", 10, "g", "per serving", 9000, ""])   # 90,000 mg / 100 g: impossible
        w.writerow(["A1", "Dup", "", "", "", "", "", ""])
        w.writerow(["A4", "Concept", "", "", "", "", "", ""])
    recs, probs = D.read_dev_list(path)
    by = {r["fdcId"]: r for r in recs}
    na = {n["nutrientId"]: n["value"] for n in by["DEV:A1"]["foodNutrients"]}
    assert na[1093] == 920.0 and na[1235] == 20.0                     # per serving -> per 100 g
    assert {n["nutrientId"]: n["value"] for n in by["DEV:A2"]["foodNutrients"]}[1093] == 14000.0
    assert any("impossible" in p for p in probs) and any("duplicate" in p for p in probs)
    assert any("missing ingredients" in p for p in probs)
    rows = F.rows_for(recs)
    a1 = [r for r in rows if r["fdcId"] == "DEV:A1"][0]
    assert a1["upf_as_written"] == "UPF" and a1["fop"] == "High: sodium, added sugars", a1["fop"]
    # round trip through FDC JSON gives the same answers
    jp = os.path.join(str(d), "dev.json")
    json.dump(D.to_fdc_json(recs), open(jp, "w"))
    recs2, _ = D.read_dev_list(jp)
    rows2 = F.rows_for(recs2)
    for x, y in zip(rows, rows2):
        for k in ("upf_as_written", "upf_all_carveouts", "fop", "gluten", "vegan", "kosher", "halal"):
            assert x.get(k) == y.get(k), (x["fdcId"], k, x.get(k), y.get(k))


def test_template_example_row_skipped(tmp_path=None):
    import tempfile, dev_skus as D
    d = tmp_path or tempfile.mkdtemp()
    t = os.path.join(str(d), "t.xlsx")
    D.write_template(t)
    recs, probs = D.read_dev_list(t)
    assert recs == [] and any("example row skipped" in p for p in probs)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok ", name)
