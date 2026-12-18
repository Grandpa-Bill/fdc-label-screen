"""Map someone's own development list (.xls, .xlsx or .csv, any column names) onto the template.

  propose_mapping(path, sheet=None)  -> dict: header row, column -> field, confidence, unit notes, unmapped
  apply_mapping(path, mapping, out)  -> writes a filled template (.xlsx) that `local` can screen

Nothing is uploaded; the file is read on this computer.
"""
import csv, difflib, os, re

FIELDS = ["sku_id", "product_name", "brand_owner", "brand_name", "food_category", "ingredients", "serving_size",
          "serving_unit", "nutrient_basis", "sodium_mg", "added_sugars_g", "saturated_fat_g", "upc", "status"]

# Rules: (field, must-match regex, must-not-match regex or None, confidence). First match wins per column.
RULES = [
    ("upc", r"\b(upc|gtin|ean|barcode|bar code)\b", None, 0.95),
    ("ingredients", r"ingredient", r"\b(count|number|cost|percent|%|id)\b", 0.95),
    ("added_sugars_g", r"added\s*sugar", None, 0.95),
    ("saturated_fat_g", r"\bsat(urated)?\.?\s*fat|\bsfa\b", r"\bun\s?sat|mono|poly|trans", 0.95),
    ("sodium_mg", r"\bsodium\b|\bna\b", r"chloride|benzoate|nitrite|citrate|phosphate", 0.9),
    ("serving_unit", r"(serving|portion).*(unit|uom)|^\s*(uom|unit)\s*$", None, 0.85),
    ("serving_size", r"(serving|portion)\s*(size|wt|weight|amount)?|\bserv\b", r"per container|servings per|unit|uom", 0.85),
    ("nutrient_basis", r"\bbasis\b|per\s*(serving|100)", r"sodium|sugar|fat", 0.8),
    ("brand_owner", r"(brand\s*owner|manufacturer|company|owner|supplier|co-?packer)", None, 0.85),
    ("brand_name", r"\bbrand\b", None, 0.8),
    ("food_category", r"categor|class|segment|product type|\btype\b", None, 0.75),
    ("status", r"stage|status|phase|gate", None, 0.8),
    ("product_name", r"(product|item|sku|formula|recipe)?\s*(name|description|desc|title)", r"brand|company|owner", 0.85),
    ("sku_id", r"\b(sku|item|formula|recipe|project|part|code|id|number|no\.?|#)\b", r"upc|gtin|name|desc", 0.75),
]
NOT_ADDED = re.compile(r"total\s*sugar|^\s*sugars?\s*(\(g\))?\s*$", re.I)


def _cells(path, sheet=None):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".xls":
        import xlrd
        wb = xlrd.open_workbook(path)
        sh = wb.sheet_by_name(sheet) if sheet else _best_sheet([(s.name, [s.row_values(i) for i in range(min(s.nrows, 30))]) for s in wb.sheets()], wb)
        sh = wb.sheet_by_name(sh) if isinstance(sh, str) else sh
        return sh.name, [sh.row_values(i) for i in range(sh.nrows)]
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        if sheet:
            ws = wb[sheet]
        else:
            name = _best_sheet([(w.title, [list(r) for r in w.iter_rows(max_row=30, values_only=True)]) for w in wb.worksheets])
            ws = wb[name]
        return ws.title, [list(r) for r in ws.iter_rows(values_only=True)]
    if ext in (".csv", ".txt", ".tsv"):
        raw = open(path, encoding="utf-8-sig", errors="replace").read()
        dialect = csv.Sniffer().sniff(raw[:5000], delimiters=",;\t|") if raw.strip() else csv.excel
        return os.path.basename(path), [row for row in csv.reader(raw.splitlines(), dialect)]
    raise ValueError("Use .xls, .xlsx or .csv")


def _score_header(row):
    hits = 0
    for v in row:
        h = str(v or "").lower()
        if any(re.search(p, h) for _, p, _, _ in RULES): hits += 1
    return hits


def _best_sheet(sheets, wb=None):
    """Pick the sheet whose top rows look most like a product list (most recognizable headers)."""
    best = max(sheets, key=lambda s: max([_score_header(r) for r in s[1]] or [0]))
    return best[0]


def propose_mapping(path, sheet=None):
    sheet_name, rows = _cells(path, sheet)
    # header row = the row within the first 30 with the most recognizable column names
    hi = max(range(min(len(rows), 30)), key=lambda i: (_score_header(rows[i]), -i)) if rows else 0
    header = [str(v or "").strip() for v in rows[hi]] if rows else []
    data = [r for r in rows[hi + 1:] if any(str(v or "").strip() for v in r)]
    mapping, conf, notes, used = {}, {}, [], set()
    for ci, h in enumerate(header):
        hl = h.lower()
        if not hl: continue
        for field, pat, neg, c in RULES:
            if field in used: continue
            if re.search(pat, hl) and not (neg and re.search(neg, hl)):
                mapping[h], conf[h] = field, c; used.add(field); break
        else:
            close = difflib.get_close_matches(hl.replace(" ", "_"), [f for f in FIELDS if f not in used], n=1, cutoff=0.75)
            if close:
                mapping[h], conf[h] = close[0], 0.6; used.add(close[0])
        if NOT_ADDED.search(hl) and h not in mapping:
            notes.append(f"'{h}' looks like TOTAL sugars, not ADDED sugars - not used for the FOP added-sugars check")
    # unit hints from headers: conversion factors to the template's units
    scale, per100 = {}, False
    for h, f in mapping.items():
        hl = h.lower()
        if f == "sodium_mg" and re.search(r"\(g\)|\bgrams?\b|\bg\b", hl) and "mg" not in hl:
            scale[f] = 1000.0; notes.append(f"'{h}' appears to be in grams; values x 1,000 to mg"); conf[h] = min(conf[h], 0.8)
        if f in ("added_sugars_g", "saturated_fat_g") and re.search(r"\bmg\b", hl):
            scale[f] = 0.001; notes.append(f"'{h}' appears to be in mg; values / 1,000 to g")
        if f in ("sodium_mg", "added_sugars_g", "saturated_fat_g") and re.search(r"100\s*g|/100|per 100", hl):
            per100 = True
    if per100: notes.append("nutrient columns are per 100 g; nutrient_basis set to 'per 100 g'")
    unit = ""
    if "serving_unit" not in mapping.values():
        for h, f in mapping.items():
            if f == "serving_size":
                if re.search(r"\bml\b|\(ml\)", h.lower()): unit = "ml"
                elif re.search(r"\(g\)|\bg\b|grams?", h.lower()): unit = "g"
        if unit: notes.append(f"serving unit taken as '{unit}' from the serving-size header")
    # sample values help the person confirm
    samples = {}
    for ci, h in enumerate(header):
        vals = [str(r[ci]).strip() for r in data[:3] if ci < len(r) and str(r[ci] or "").strip()]
        samples[h] = vals
    missing = [f for f in ("sku_id", "product_name", "ingredients") if f not in mapping.values()]
    return {"file": path, "sheet": sheet_name, "header_row": hi + 1, "rows": len(data), "scale": scale, "per_100g": per100, "serving_unit": unit,
            "mapping": mapping, "confidence": conf, "notes": notes, "samples": samples,
            "unmapped": [h for h in header if h and h not in mapping], "missing_required": missing}


def apply_mapping(path, proposal, out, overrides=None):
    """Write a filled template. overrides: {'Their header': 'field' or ''} to correct the proposal."""
    import dev_skus as D
    m = dict(proposal["mapping"])
    for k, v in (overrides or {}).items():
        if v: m[k] = v
        else: m.pop(k, None)
    _, rows = _cells(path, proposal["sheet"])
    hi = proposal["header_row"] - 1
    header = [str(v or "").strip() for v in rows[hi]]
    col = {f: header.index(h) for h, f in m.items() if h in header}
    D.write_template(out)
    from openpyxl import load_workbook
    wb = load_workbook(out); ws = wb["Development SKUs"]
    ws.delete_rows(2, 1)                                   # drop the example row
    n = 0
    for r in rows[hi + 1:]:
        if not any(str(v or "").strip() for v in r): continue
        rec = {f: (r[i] if i < len(r) else "") for f, i in col.items()}
        for f, k in proposal.get("scale", {}).items():
            if rec.get(f) not in (None, ""):
                try: rec[f] = round(float(str(rec[f]).replace(",", "")) * k, 4)
                except ValueError: pass
        if proposal.get("per_100g") and not rec.get("nutrient_basis"): rec["nutrient_basis"] = "per 100 g"
        if proposal.get("serving_unit") and not rec.get("serving_unit"): rec["serving_unit"] = proposal["serving_unit"]
        if not rec.get("sku_id"): rec["sku_id"] = f"ROW-{n + 1}"
        ws.append([rec.get(f, "") for f in FIELDS]); n += 1
    wb.save(out)
    return n
