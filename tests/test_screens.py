"""Run:  python -m pytest tests   (or just:  python tests/test_screens.py)

Two kinds of test:
  1. Hand-checked cases: each expectation was worked out by a person from the rule text.
  2. Regression fixtures: 30 real FDC records (public domain) with the results the current rules give.
     If a rule change moves one of these, check the product by hand before updating the fixture.
"""
import json, os, re, sys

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


TRAPS = [  # wording that misled the rules before 1.3.1: (screen, ingredients, product name, expected)
    ("vegan", "GOAT MILK, CULTURES", "", "no"), ("vegan", "GOAT'S MILK", "", "no"), ("vegan", "OAT MILK", "", "eligible (unverified)"),
    ("vegan", "SUGAR, GELATINE", "", "no"), ("vegan", "LACTOSE-FREE MILK, SALT", "", "no"), ("vegan", "SUGAR. GELATIN-FREE", "", "eligible (unverified)"),
    ("vegan", "SARDINES, OLIVE OIL", "", "no"), ("vegan", "T-BONE STEAK", "", "no"), ("vegan", "SALT, STEAK SEASONING", "", "eligible (unverified)"),
    ("vegan", "OYSTER MUSHROOMS, SALT", "", "eligible (unverified)"), ("vegan", "COCONUT MEAT", "", "eligible (unverified)"),
    ("vegan", "CACAO BUTTER, DATES", "", "eligible (unverified)"), ("vegan", "DAIRY-FREE CHEESE, SALT", "", "eligible (unverified)"),
    ("vegan", "COCOA MASS. MAY CONTAIN MILK.", "", "check"), ("vegan", "MILK, COCOA. MAY CONTAIN NUTS.", "", "no"),
    ("gluten", "DATES. MAY CONTAIN WHEAT", "", "check"), ("gluten", "WHEAT-FREE TAMARI, BARLEY MALT", "", "no"),
    ("kosher", "OYSTER MUSHROOMS, SALT", "", "eligible (unverified)"), ("kosher", "OYSTER SAUCE", "", "no"), ("kosher", "TURKEY BACON, SALT", "", "check"),
    ("kosher", "BACON", "", "no"), ("kosher", "GOAT CHEESE, BEEF", "", "no"), ("kosher", "WHEY, SALT", "", "check"),
    ("kosher", "CUCUMBERS, SALT", "KOSHER DILL SPEARS", "eligible (unverified)"), ("kosher", "FLOUR, YEAST", "KOSHER BREAD", "labelled kosher"),
    ("halal", "ROOT BEER FLAVOR, SUGAR", "", "eligible (unverified)"), ("halal", "BEER, SALT", "", "no"), ("halal", "TEQUILA, LIME", "", "no"),
    ("halal", "BOURBON VANILLA BEANS", "", "eligible (unverified)"), ("halal", "BOURBON VANILLA EXTRACT", "", "check"), ("halal", "TURKEY BACON", "", "check"),
]


def test_misleading_wording():
    for screen, ing, name, want in TRAPS:
        got = L.vegan(ing) if screen == "vegan" else getattr(L, screen)(ing, name)
        assert got[0] == want, (screen, ing, name, got)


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


def _fake_fdc(d):
    """A tiny local database with awkward barcodes and company names."""
    import sqlite3
    path = os.path.join(d, "fdc.db"); c = sqlite3.connect(path)
    c.executescript("""create table foods(fdc_id integer primary key, description text, food_category text);
        create table branded_food(fdc_id integer primary key, brand_owner text, brand_name text, gtin_upc text, ingredients text, serving_size real, serving_size_unit text, modified_date text);
        create table food_nutrients(fdc_id integer, nutrient_key text, amount real); create table db_meta(key text, value text);
        create table company_names(brand_owner text, company text, basis text); insert into db_meta values('fdc_release_date','2026-10-29');""")
    for i, owner, upc, ing in ((1, "Acme Foods Inc.", "012345678905", "GOAT MILK, SALT"), (2, "ACME FOODS", "0-41190-08667-2", "WATER, SUGAR"),
                               (3, "Tasty Sub LLC", "00099999999990", "RICE"), (4, "Pacmen Ltd", "77777777", "OATS")):
        c.execute("insert into foods values(?,?,?)", (i, f"PRODUCT {i}", "Snacks"))
        c.execute("insert into branded_food values(?,?,?,?,?,?,?,?)", (i, owner, "", upc, ing, 30, "g", "2024-01-02"))
        c.execute("insert into food_nutrients values(?,?,?)", (i, "sodium_mg", 2000))
    c.executemany("insert into company_names values(?,?,?)", [("Acme Foods Inc.", "Acm\u00e9", "same name"), ("ACME FOODS", "Acm\u00e9", "same name"),
                                                              ("Tasty Sub LLC", "Acm\u00e9", "subsidiary"), ("Pacmen Ltd", "Pacmen Ltd", "automatic")])
    c.commit(); c.close(); return path


def test_random_usda_errors_are_retried():
    import io, tempfile, urllib.error
    calls, saved = [], (F.CACHE, F.urllib.request.urlopen, F.time.sleep)
    class Reply(io.BytesIO): headers = {}
    def urlopen(url, timeout=0):
        calls.append(url)
        if len(calls) <= 5: raise urllib.error.HTTPError(url, 400, "Bad Request", {}, None)
        return Reply(b'{"foods": [], "totalHits": 0}')
    try:
        F.CACHE, F.urllib.request.urlopen, F.time.sleep = os.path.join(tempfile.mkdtemp(), "c.db"), urlopen, lambda s: None
        f = F.FDC("test"); assert f.search("x")["totalHits"] == 0 and len(calls) == 6, calls
        f.db.close()
    finally: F.CACHE, F.urllib.request.urlopen, F.time.sleep = saved


def test_local_database_first():
    import contextlib, io, tempfile
    from openpyxl import load_workbook
    d = tempfile.mkdtemp(); live, fail = [], [False]
    def search(self, query, page=1, size=200):
        live.append(query)
        if fail[0]: sys.exit("DEMO_KEY limit reached")
        return {"foods": [{"fdcId": 9, "gtinUpc": "555555555555", "brandOwner": "Live Co", "description": "LIVE", "ingredients": "RICE"}], "totalPages": 1, "totalHits": 1}
    def run(*argv):
        out = io.StringIO(); live.clear()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): code = _run(*argv)
        return code, out.getvalue()
    def sheet(path):
        wb = load_workbook(path); rows = list(wb["SKUs"].iter_rows(values_only=True))
        return [dict(zip(rows[0], r)) for r in rows[1:]], {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True) if r[0]}
    saved = F.FDC.search, F.ALIASES, F.CACHE, F.get_key, os.environ.get("FDC_LOCAL_DB")
    F.FDC.search, F.ALIASES, F.CACHE, F.get_key = search, os.path.join(d, "a.json"), os.path.join(d, "c.db"), lambda: "test"
    try:
        os.environ["FDC_LOCAL_DB"] = _fake_fdc(d); x = os.path.join(d, "x.xlsx")
        code, _ = run("upc", "12345678905", "041190086672", "99999999990", "--out", x)           # zeros, dashes
        rows, meta = sheet(x); assert code is None and not live and [r["fdcId"] for r in rows] == [1, 2, 3], (live, rows)
        assert rows[0]["vegan"] == "no" and rows[0]["fop"].startswith("High: sodium") and rows[0]["modifiedDate"] == "2024-01-02", rows[0]
        assert "2026-10-29" in meta["Pulled from"] and "3 SKUs" in meta["Pulled from"], meta
        run("upc", "012345678905", "555555555555", "--out", x); rows, meta = sheet(x)                # second one is only at USDA
        assert [r["recordSource"] for r in rows] == ["local database", "live USDA"] and len(live) == 1 and "live" in meta["Pulled from"], meta
        run("upc", "16000442894"); assert len(live) == 1 and {"16000442894", "016000442894", "0016000442894", "00016000442894"} <= set(re.findall(r"\d+", live[0])), live   # zeros Excel dropped
        fail[0] = True; code, out = run("upc", "012345678905", "555555555555", "--out", x); rows, meta = sheet(x)
        assert code is None and len(rows) == 1 and "555555555555" in meta["Not found"], (out, meta)
        fail[0] = False; run("upc", "012345678905", "--live"); assert len(live) == 1, "--live must skip the local database"
        code, out = run("brand", "acme's", "--out", x); rows, meta = sheet(x)                        # accent, capitals, possessive
        assert len(rows) == 3 and not live and "ownership not verified" in out and "not confirmed" in meta["Company spellings"], out
        F.save_alias("Acme", ["ACME FOODS"]); run("brand", "Acme", "--out", x); rows, meta = sheet(x)
        assert len(rows) == 1 and "Company spellings" not in meta, "a saved alias must win"
        code, out = run("owners", "acme"); assert "Acme Foods Inc." in out and "Tasty Sub" in out and not live, out
        code, out = run("owners", "nobody"); assert live, "an unknown owner must be searched live"
        os.environ["FDC_LOCAL_DB"] = os.path.join(d, "missing.db"); code, out = run("upc", "555555555555"); assert "can't be used" in out and live, out
        os.environ["FDC_LOCAL_DB"] = "off"; fail[0] = True; assert run("upc", "1")[0] == "DEMO_KEY limit reached"    # no local database: as before
    finally:
        F.FDC.search, F.ALIASES, F.CACHE, F.get_key = saved[:4]
        os.environ.pop("FDC_LOCAL_DB", None)
        if saved[4] is not None: os.environ["FDC_LOCAL_DB"] = saved[4]


def test_packed_copy_and_name_search():
    import collections, sqlite3, tempfile, contextlib, io, local_db as L
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")); import pack_db
    d = tempfile.mkdtemp(); src = _fake_fdc(d); c = sqlite3.connect(src)
    for col in ("discontinued_date", "market_country"): c.execute(f"alter table branded_food add column {col} text")
    for i, owner, brand in ((10, "Big Snack Co", "Zippy-O"), (11, "Big Snack Co", "Big Snack's Zippy O"), (12, "Other LLC", "ZIPPY O TOYS"), (16, "Parent Company US", "Parent's Zippy-O"),
                            (13, "Shopmart Stores, Inc.", "OWN"), (14, "Shopmart Cleaning", "MOP"), (15, "F. Nobody & Sons", "F. Nobody & Sons")):
        c.execute("insert into foods values(?,?,?)", (i, "CAF\u00c9 | 50% \"X\"", None))
        c.execute("insert into branded_food values(?,?,?,?,?,?,?,?,?,?)", (i, owner, brand, str(i) * 6, None if i == 10 else "RICE", 12.5, "ml", None, None, None))
    c.execute("insert into foods values(17,'SOLD ITEM',null)"); c.execute("insert into branded_food values(17,'ACME FOODS','SOLD','171717171717','RICE',1,'g',null,null,null)")
    c.execute("create table product_names(fdc_id integer primary key, brand text, brand_basis text, name text)"); c.execute("insert into product_names values(10,'Zippy-O',\"owner's spelling\",'Caf\u00e9 Bites')")
    c.execute("create table company_brands(brand_owner text, brand_name text, company text)"); c.execute("insert into company_brands values('ACME FOODS','SOLD','Buyer')")
    c.execute("insert into company_brands values('Shopmart Cleaning','MOP','Mop Buyer')")      # a buyer with no label records of its own
    c.execute("insert into company_names values('Buyer Inc','Buyer','confirmed')"); c.commit(); c.close(); pack, out = os.path.join(d, "x.pack"), os.path.join(d, "x.db")
    with contextlib.redirect_stdout(io.StringIO()): pack_db.pack(src, pack)
    L.unpack(pack, out); a, b = L.LocalDB(src), L.LocalDB(out)
    assert a._records("1", ()) == b._records("1", ()) and b.release == "2026-10-29"
    z = b.by_brand("Zippy-O")[0]; assert (z["displayBrand"], z["displayName"], z["brandBasis"]) == ("Zippy-O", "Caf\u00e9 Bites", "owner's spelling"), z
    f = b.find("zippy-o"); assert [x for x, _ in f["brands"]] == ["Zippy-O"] and [x[0] for x in f["family"]] == ["Big Snack's Zippy O", "Parent's Zippy-O"] and "ZIPPY O TOYS" in f["similar"][0][0], f
    f = b.find("acme"); assert ("ACME FOODS", "same name", 1) in f["owners"] and f["similar"][0] == ("SOLD (now owned by Buyer)", 1), f
    assert [x["fdcId"] for x in b.by_company("ACME FOODS", f["company"])] == [2] and b.find("Buyer")["family"] == [("SOLD", "ACME FOODS", 1)]
    f = b.find("mop buyer"); assert f["company"] == "Mop Buyer" and not f["owners"] and f["family"] == [("MOP", "Shopmart Cleaning", 1)], f
    look = F.Lookup.__new__(F.Lookup); look.local, look.used, look.suggested, look.left_out = b, collections.Counter(), [], []
    with contextlib.redirect_stdout(io.StringIO()): got, _ = look.names(["Mop Buyer"], 1)
    assert [x["brandName"] for x in got] == ["MOP"], got
    f = b.find("Shopmart"); assert [x[0] for x in f["owners"]] == ["Shopmart Stores, Inc."] and f["similar"] == [("Shopmart Cleaning", 1)], f
    assert b.find("Nobody")["loose"] and not b.find("Nowhere")["brands"]
    raw = bytearray(open(pack, "rb").read()); raw[-5] ^= 1
    with open(pack, "wb") as fh: fh.write(raw)
    try: L.unpack(pack, os.path.join(d, "bad.db")); assert False, "a damaged file must be refused"
    except ValueError: assert not os.path.exists(os.path.join(d, "bad.db"))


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
