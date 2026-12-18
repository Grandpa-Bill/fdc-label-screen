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


def test_mapper_messy_xlsx(tmp_path=None):
    import tempfile, mapper as M, dev_skus as D
    from openpyxl import Workbook
    d = tmp_path or tempfile.mkdtemp(); path = os.path.join(str(d), "pipeline.xlsx")
    wb = Workbook(); wb.active.title = "Notes"; wb.active.append(["see next tab"])
    ws = wb.create_sheet("R&D Pipeline")
    ws.append(["ACME - R&D PIPELINE"]); ws.append(["confidential"]); ws.append([])
    ws.append(["Item #", "Description", "Ingredient Statement", "Serving Size (g)", "Sodium (g)",
               "Total Sugars (g)", "Added Sugar (g)", "Sat Fat (g)", "Cost/kg"])
    ws.append(["RD-1", "BBQ Sauce", "TOMATO PASTE, VINEGAR, SALT", 35, 0.62, 6, 5, 0, 3.1])
    wb.save(path)
    p = M.propose_mapping(path)
    assert p["sheet"] == "R&D Pipeline" and p["header_row"] == 4
    m = p["mapping"]
    assert m["Item #"] == "sku_id" and m["Description"] == "product_name" and m["Ingredient Statement"] == "ingredients"
    assert m["Sodium (g)"] == "sodium_mg" and p["scale"]["sodium_mg"] == 1000.0
    assert "Total Sugars (g)" not in m and m["Added Sugar (g)"] == "added_sugars_g"
    out = os.path.join(str(d), "filled.xlsx"); M.apply_mapping(path, p, out)
    recs, probs = D.read_dev_list(out)
    na = {n["nutrientId"]: n["value"] for n in recs[0]["foodNutrients"]}
    assert abs(na[1093] - 620 * 100 / 35) < 0.01                   # 0.62 g/serving -> mg -> per 100 g


def test_reformulation_matching():
    import reformulation as R
    old = {"fdcId": 1, "description": "BARBECUE SAUCE, MESQUITE SMOKE", "foodCategory": "BBQ",
           "ingredients": "HIGH FRUCTOSE CORN SYRUP, VINEGAR, WATER, TOMATO PASTE, MODIFIED FOOD STARCH*, SALT, POTASSIUM SORBATE (TO PRESERVE FRESHNESS)",
           "gtinUpc": "021000679379"}
    other = {"fdcId": 2, "description": "MAYONNAISE", "foodCategory": "Mayo", "ingredients": "SOYBEAN OIL, EGGS, VINEGAR", "gtinUpc": "1"}
    dev = {"fdcId": "DEV:P1", "description": "MESQUITE SMOKE BBQ SAUCE - CLEAN LABEL", "foodCategory": "BBQ",
           "ingredients": "TOMATO PASTE, VINEGAR, WATER, MOLASSES, SALT", "gtinUpc": ""}
    top = R.find_previous(dev, [old, other])
    assert top[0]["record"]["fdcId"] == 1 and top[0]["band"] in ("likely", "possible")
    assert R.score(dict(dev, gtinUpc="21000679379"), old)[0] == 1.0          # UPC match ignores leading zeros
    added, removed, moved = R.ingredient_changes(old["ingredients"], dev["ingredients"])
    assert "MOLASSES" in added and "MODIFIED FOOD STARCH" in removed and "POTASSIUM SORBATE" in removed
    assert any(x.startswith("TOMATO PASTE") for x in moved)
    rows = F.rows_for([old, dev])
    ch = R.change_rows(rows[1], rows[0], dev, old, top[0])
    kinds = {c["change"] for c in ch}
    assert "UPF triggers removed" in kinds and "Ingredients removed" in kinds



def _run(*argv):
    """Run the command line in-process; returns the exit code (None = normal finish)."""
    old = sys.argv; sys.argv = ["fdc_upf.py", *argv]
    try: F.main()
    except SystemExit as e: return e.code
    finally: sys.argv = old


def test_contact_line_is_opt_in(tmp_path=None):
    import tempfile, dev_skus as D
    from openpyxl import load_workbook
    d = str(tmp_path or tempfile.mkdtemp())
    cells = lambda p: [str(v) for ws in load_workbook(p) for row in ws.iter_rows(values_only=True) for v in row if v]
    src = os.path.join(d, "dev.csv")
    with open(src, "w") as fh: fh.write("sku_id,product_name,ingredients\nA1,Sauce,\"TOMATOES, SUGAR\"\n")
    plain, signed, tmpl = (os.path.join(d, n) for n in ("plain.xlsx", "signed.xlsx", "t.xlsx"))
    assert _run("local", src, "--out", plain) is None
    assert _run("local", src, "--out", signed, "--contact", "Pat, pat@example.com") is None
    D.write_template(tmpl)
    for p in (plain, tmpl):
        c = cells(p); assert "Contact" not in c and not any("@" in v or "877-" in v for v in c), p
    c = cells(signed); assert c[c.index("Contact") + 1] == "Pat, pat@example.com"


def test_key_not_accepted_on_command_line():
    assert _run("text", "WATER", "--key", "not-a-real-key") == 2      # argparse: unrecognized argument
    saved = os.environ.get("FDC_API_KEY"); os.environ["FDC_API_KEY"] = "from-env"
    try: assert F.get_key() == "from-env"
    finally:
        if saved is None: del os.environ["FDC_API_KEY"]
        else: os.environ["FDC_API_KEY"] = saved


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok ", name)
