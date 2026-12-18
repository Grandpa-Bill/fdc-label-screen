"""Development SKUs: products not yet in FoodData Central.

Converts a product-development list (Excel or CSV) into FoodData Central Branded Foods records, so the
same UPF, FOP, gluten-free, vegan, kosher and halal screens run on them. Runs entirely on your computer:
no API call, nothing uploaded. Unreleased formulations stay private.

  template  ->  write_template(path)      an Excel template with instructions and FDC category names
  read      ->  read_dev_list(path)       rows -> FDC-shaped records + a list of problems found
  export    ->  to_fdc_json(records)      the records in FDC's Branded Foods JSON layout
"""
import csv, datetime, json, os, re

# Columns in the template: (name, required, help text)
COLUMNS = [
    ("sku_id", True, "Your internal code for the product (any text). Must be unique in the file."),
    ("product_name", True, "Product name as it will appear on the label, e.g. 'Smoky BBQ Sauce'."),
    ("brand_owner", False, "Company that will own the brand, as it will appear in FDC. Defaults to 'Development'."),
    ("brand_name", False, "Brand name on the pack."),
    ("food_category", False, "FDC branded food category (see the Categories sheet). Needed for some carve-outs, e.g. Yogurt, Cheese."),
    ("ingredients", True, "Full ingredient statement in label order. Put sub-ingredients in brackets: "
                          "'CHEESE (MILK, CULTURES, SALT, ENZYMES)'. Include 2% OR LESS OF ... as printed."),
    ("serving_size", False, "Labelled serving size, a number, e.g. 30. Needed for the FOP screen."),
    ("serving_unit", False, "g or ml."),
    ("nutrient_basis", False, "'per serving' (as on the Nutrition Facts panel) or 'per 100 g'. Default: per serving."),
    ("sodium_mg", False, "Sodium, mg, on the basis above."),
    ("added_sugars_g", False, "Added sugars, g, on the basis above. Leave blank if unknown; 0 if none."),
    ("saturated_fat_g", False, "Saturated fat, g, on the basis above."),
    ("upc", False, "UPC/GTIN if assigned (optional)."),
    ("status", False, "Your stage, e.g. 'concept', 'bench', 'pilot' (free text, carried to the report)."),
]
NUTRIENTS = {  # column -> (FDC nutrient id, FDC name, unit, max plausible per 100 g)
    "sodium_mg": (1093, "Sodium, Na", "MG", 40000.0),
    "added_sugars_g": (1235, "Sugars, added", "G", 100.0),
    "saturated_fat_g": (1258, "Fatty acids, total saturated", "G", 100.0),
}
ALIASES = {  # tolerate common header variations
    "sku": "sku_id", "code": "sku_id", "item": "sku_id", "name": "product_name", "description": "product_name",
    "product": "product_name", "brand owner": "brand_owner", "owner": "brand_owner", "brand": "brand_name",
    "category": "food_category", "ingredient statement": "ingredients", "ingredient list": "ingredients",
    "serving": "serving_size", "serving size": "serving_size", "unit": "serving_unit", "serving unit": "serving_unit",
    "basis": "nutrient_basis", "sodium": "sodium_mg", "sodium (mg)": "sodium_mg", "added sugars": "added_sugars_g",
    "added sugar": "added_sugars_g", "added sugars (g)": "added_sugars_g", "saturated fat": "saturated_fat_g",
    "saturated fat (g)": "saturated_fat_g", "sat fat": "saturated_fat_g", "gtin": "upc", "stage": "status",
}

HERE = os.path.dirname(os.path.abspath(__file__))
CATEGORY_FILE = os.path.join(HERE, "..", "data", "fdc_categories.json")


def _norm(h):
    h = str(h or "").strip().lower().replace("_", " ")
    h = re.sub(r"\s+", " ", h)
    key = h.replace(" ", "_")
    names = {c for c, _, _ in COLUMNS}
    return key if key in names else ALIASES.get(h, key)


def _num(v):
    if v is None or str(v).strip() == "": return None
    try: return float(str(v).replace(",", "").strip())
    except ValueError: return "bad"


def write_template(path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = "Development SKUs"
    hdr, fill, req = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="800020"), PatternFill("solid", fgColor="5A0016")
    ws.append([c for c, _, _ in COLUMNS])
    for i, (c, r, _) in enumerate(COLUMNS, 1):
        cell = ws.cell(row=1, column=i); cell.font = hdr; cell.fill = req if r else fill
        ws.column_dimensions[get_column_letter(i)].width = 60 if c == "ingredients" else 18
    ws.append(["DEV-001", "Example Tomato Sauce", "Example Foods Inc.", "Example", "Tomatoes",
               "TOMATO PUREE (WATER, TOMATO PASTE), DICED TOMATOES, OLIVE OIL, SALT, GARLIC, BASIL, CITRIC ACID",
               125, "g", "per serving", 480, 0, 0.5, "", "bench"])
    ws.freeze_panes = "A2"
    for col, opts in (("serving_unit", '"g,ml"'), ("nutrient_basis", '"per serving,per 100 g"')):
        i = [c for c, _, _ in COLUMNS].index(col) + 1
        dv = DataValidation(type="list", formula1=opts, allow_blank=True); ws.add_data_validation(dv)
        dv.add(f"{get_column_letter(i)}2:{get_column_letter(i)}2000")
    hw = wb.create_sheet("How to fill in")
    hw.append(["Column", "Required", "What to enter"])
    for c in hw[1]: c.font = hdr; c.fill = fill
    for c, r, t in COLUMNS: hw.append([c, "yes" if r else "", t])
    hw.append([]); hw.append(["Notes"])
    for line in ["Delete the example row before screening.",
                 "Write ingredients exactly as the label will read. The screens read the words, so spelling matters.",
                 "Nutrients are only needed for the front-of-package (FOP) screen.",
                 "This file never leaves your computer. The screen runs locally with no internet call.",
                 "Products flagged UPF for preservatives, gums or starch? For clean-label reformulation help, contact "
                 "Crush Dynamics sales: inquiries@crushdynamics.com, 877-652-7874, https://crushdynamics.com/contact/"]:
        hw.append(["", "", line])
    hw.column_dimensions["A"].width = 18; hw.column_dimensions["B"].width = 10; hw.column_dimensions["C"].width = 110
    for row in hw.iter_rows(min_row=2):
        row[2].alignment = Alignment(wrap_text=True)
    try:
        cats = json.load(open(CATEGORY_FILE))
        cs = wb.create_sheet("Categories"); cs.append(["FDC branded food category"]); cs["A1"].font = Font(bold=True)
        for c in cats: cs.append([c])
        cs.column_dimensions["A"].width = 60
        i = [c for c, _, _ in COLUMNS].index("food_category") + 1
        dv = DataValidation(type="list", formula1=f"=Categories!$A$2:$A${len(cats) + 1}", allow_blank=True,
                            showErrorMessage=False)
        ws.add_data_validation(dv); dv.add(f"{get_column_letter(i)}2:{get_column_letter(i)}2000")
    except FileNotFoundError:
        pass
    wb.save(path)


def _rows(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb["Development SKUs"] if "Development SKUs" in wb.sheetnames else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [_norm(h) for h in next(it)]
        for i, row in enumerate(it, 2):
            if any(v not in (None, "") for v in row):
                yield i, dict(zip(head, row))
    elif ext in (".csv", ".txt"):
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rd = csv.reader(fh); head = [_norm(h) for h in next(rd)]
            for i, row in enumerate(rd, 2):
                if any(v.strip() for v in row):
                    yield i, dict(zip(head, row))
    else:
        raise ValueError("Use .xlsx or .csv")


def read_fdc_json(path):
    """Read FDC Branded Foods JSON (a download file, or one written by to_fdc_json)."""
    d = json.load(open(path, encoding="utf-8"))
    items = d.get("BrandedFoods", d) if isinstance(d, dict) else d
    recs = []
    for o in items:
        r = dict(o)
        r["foodCategory"] = o.get("foodCategory") or o.get("brandedFoodCategory", "")
        r.setdefault("devStatus", "")
        recs.append(r)
    return recs, []


def read_dev_list(path):
    """Return (records, problems). Records use the FDC search-API layout the screens already read."""
    if os.path.splitext(path)[1].lower() == ".json":
        return read_fdc_json(path)
    records, problems, seen = [], [], set()
    for line, r in _rows(path):
        sku = str(r.get("sku_id") or "").strip()
        name = str(r.get("product_name") or "").strip()
        ing = str(r.get("ingredients") or "").strip()
        where = f"row {line} ({sku or name or 'no id'})"
        if sku == "DEV-001" and name == "Example Tomato Sauce":
            problems.append(f"{where}: example row skipped"); continue
        if not sku: problems.append(f"{where}: missing sku_id")
        if sku and sku in seen:
            problems.append(f"{where}: duplicate sku_id - row skipped"); continue
        seen.add(sku)
        if not name: problems.append(f"{where}: missing product_name")
        if not ing: problems.append(f"{where}: missing ingredients - UPF and certification screens skipped")
        serv = _num(r.get("serving_size"))
        unit = str(r.get("serving_unit") or "").strip().lower()
        if serv == "bad": problems.append(f"{where}: serving_size is not a number"); serv = None
        if unit and unit not in ("g", "ml"): problems.append(f"{where}: serving_unit '{unit}' - use g or ml"); unit = ""
        basis = str(r.get("nutrient_basis") or "per serving").strip().lower()
        per100 = "100" in basis
        nutrients = []
        for col, (nid, nname, nunit, cap) in NUTRIENTS.items():
            v = _num(r.get(col))
            if v is None: continue
            if v == "bad": problems.append(f"{where}: {col} is not a number"); continue
            if not per100:
                if not serv:
                    problems.append(f"{where}: {col} given per serving but no serving_size - skipped"); continue
                v = v * 100.0 / serv          # FDC stores nutrients per 100 g / 100 ml
            if v > cap:
                problems.append(f"{where}: {col} = {v:.0f} per 100 g looks impossible - check the basis/units")
            nutrients.append({"nutrientId": nid, "nutrientName": nname, "unitName": nunit, "value": round(v, 3)})
        records.append({
            "fdcId": f"DEV:{sku}", "dataType": "Branded (development)", "description": name.upper(),
            "brandOwner": str(r.get("brand_owner") or "Development").strip(),
            "brandName": str(r.get("brand_name") or "").strip(),
            "foodCategory": str(r.get("food_category") or "").strip(),
            "ingredients": ing.upper(), "gtinUpc": str(r.get("upc") or "").strip(),
            "servingSize": serv, "servingSizeUnit": unit.upper() if unit else "",
            "foodNutrients": nutrients, "publishedDate": "", "devStatus": str(r.get("status") or "").strip(),
        })
    return records, problems


def to_fdc_json(records):
    """FDC Branded Foods download layout ({"BrandedFoods": [...]}) for the converted records."""
    out = []
    for r in records:
        out.append({
            "fdcId": r["fdcId"], "dataType": "Branded", "description": r["description"],
            "brandOwner": r["brandOwner"], "brandName": r["brandName"], "gtinUpc": r["gtinUpc"],
            "brandedFoodCategory": r["foodCategory"], "ingredients": r["ingredients"],
            "servingSize": r["servingSize"], "servingSizeUnit": r["servingSizeUnit"],
            "marketCountry": "United States", "dataSource": "Development list",
            "publicationDate": datetime.date.today().isoformat(),
            "foodNutrients": [{"nutrient": {"id": n["nutrientId"], "name": n["nutrientName"], "unitName": n["unitName"]},
                               "amount": n["value"]} for n in r["foodNutrients"]],
        })
    return {"BrandedFoods": out}
