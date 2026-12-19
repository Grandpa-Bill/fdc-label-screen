"""Find the previous version of a development product in FoodData Central, and list what changed.

Most products in development are reformulations of something already on shelf. For each development SKU:
  1. Same UPC in FDC                                   -> match (score 1.0)
  2. Otherwise, within the company's brand-owner spellings, score every FDC product on
       product-name similarity (55%), shared ingredients (30%) and same FDC category (15%)
     likely >= 0.70   possible 0.50-0.70   below that: treated as a new product
  3. For a match, compare ingredients (added / removed / moved) and every screen before vs after.
"""
import difflib, re

NOISE = re.compile(r"\b(NEW|IMPROVED|REFORMULATED|REFORMULATION|CLEAN LABEL|CLEAN-LABEL|LESS SUGAR|REDUCED SUGAR|NO SUGAR ADDED|"
                   r"LOWER SODIUM|REDUCED SODIUM|LIGHT|LITE|V\d+|VERSION \d+|DEV|PROTOTYPE|TRIAL|BENCH|PILOT|DRAFT|"
                   r"\d+(\.\d+)? ?(OZ|G|KG|ML|L|LB|CT|FL OZ))\b")
FILLER = re.compile(r"^(INGREDIENTS?:|CONTAINS (2%|LESS THAN 2%|2% OR LESS)( OR LESS)? OF:?|LESS THAN 2% OF:?|AND)\s*")


def _name_tokens(desc, brand=""):
    d = (desc or "").upper()
    d = NOISE.sub(" ", d)
    for b in re.split(r"[^A-Z0-9]+", (brand or "").upper()):
        if len(b) > 2: d = re.sub(rf"\b{re.escape(b)}\b", " ", d)
    toks = [t for t in re.split(r"[^A-Z0-9]+", d) if len(t) > 1]
    return list(dict.fromkeys(toks))          # FDC often repeats words ("ORIGINAL, ORIGINAL")


def top_ingredients(text):
    """Top-level ingredient names, sub-ingredient lists and qualifiers removed."""
    out, depth, cur = [], 0, ""
    for ch in (text or "").upper():
        if ch in "([{": depth += 1; continue
        if ch in ")]}": depth = max(0, depth - 1); continue
        if depth: continue
        if ch in ",;.":
            if cur.strip(): out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip(): out.append(cur.strip())
    clean = []
    for x in out:
        x = FILLER.sub("", x).replace("*", "").replace("\u2020", "").strip()
        x = re.sub(r"\b(ORGANIC|NATURAL)\s+", lambda m: m.group(0) if "FLAVOR" in x else "", x)
        x = re.sub(r"\s+", " ", x)
        if x: clean.append(x)
    return clean


def _jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def score(dev, cand):
    if dev.get("gtinUpc") and re.sub(r"\D", "", dev["gtinUpc"]).lstrip("0") == re.sub(r"\D", "", cand.get("gtinUpc", "")).lstrip("0"):
        return 1.0, "same UPC"
    dn = _name_tokens(dev.get("description"), dev.get("brandName"))
    cn = _name_tokens(cand.get("description"), cand.get("brandName"))
    name = max(_jaccard(dn, cn), difflib.SequenceMatcher(None, " ".join(sorted(dn)), " ".join(sorted(cn))).ratio() * 0.9)
    ing = _jaccard(top_ingredients(dev.get("ingredients")), top_ingredients(cand.get("ingredients")))
    cat = 1.0 if dev.get("foodCategory") and dev.get("foodCategory", "").lower() == (cand.get("foodCategory") or "").lower() else 0.0
    s = 0.55 * name + 0.30 * ing + 0.15 * cat
    return round(s, 3), f"name {name:.2f}, ingredients {ing:.2f}, category {'same' if cat else 'different/unknown'}"


def band(s):
    return "likely" if s >= 0.70 else ("possible" if s >= 0.50 else "new product")


def find_previous(dev, candidates, top=3):
    """Best candidates first. 'confirm' is True when the person should choose: a 'possible' match,
    or a runner-up within 0.05 of the best."""
    scored = sorted(((score(dev, c) + (c,)) for c in candidates), key=lambda t: -t[0])
    out = [{"score": s, "band": band(s), "why": why, "record": c, "confirm": False} for s, why, c in scored[:top]]
    if out and out[0]["band"] != "new product":
        close = len(out) > 1 and out[0]["score"] - out[1]["score"] < 0.05 and out[1]["band"] != "new product"
        out[0]["confirm"] = out[0]["band"] == "possible" or close
        if close: out[0]["why"] += f"; runner-up {out[1]['score']:.2f} is close"
    return out


def ingredient_changes(old_text, new_text):
    old, new = top_ingredients(old_text), top_ingredients(new_text)
    added = [x for x in new if x not in old]
    removed = [x for x in old if x not in new]
    moved = []
    for x in new:
        if x in old:
            i, j = old.index(x), new.index(x)
            if abs(i - j) >= 2: moved.append(f"{x} ({i + 1}->{j + 1})")
    return added, removed, moved


SCREENS = [("UPF (as written)", "upf_as_written"), ("UPF (with carve-outs)", "upf_with_carveouts"),
           ("UPF (all carve-outs)", "upf_all_carveouts"), ("FOP", "fop"), ("Gluten-free", "gluten"),
           ("Vegan", "vegan"), ("Kosher", "kosher"), ("Halal", "halal")]


def _triggers(row):
    parts = filter(None, ((row.get("test_a") or "") + "; " + (row.get("test_b") or "")).split("; "))
    return {p.split(":")[0].strip() for p in parts}


def change_rows(dev_row, prev_row, dev_rec, prev_rec, match):
    """Rows for the 'Reformulation changes' sheet: one line per thing that changed."""
    added, removed, moved = ingredient_changes(prev_rec.get("ingredients"), dev_rec.get("ingredients"))
    base = {"dev_sku": dev_row["fdcId"], "dev_product": dev_row["description"],
            "previous_fdcId": prev_row["fdcId"], "previous_product": prev_row["description"],
            "previous_published": prev_rec.get("publishedDate") or prev_rec.get("modifiedDate", ""), "match": f"{match['band']} ({match['score']:.2f}: {match['why']})"}
    out = []
    for label, key in SCREENS:
        b, a = prev_row.get(key, ""), dev_row.get(key, "")
        if b != a: out.append(dict(base, change=label, before=b, after=a))
    tb, ta = _triggers(prev_row), _triggers(dev_row)
    if tb - ta: out.append(dict(base, change="UPF triggers removed", before="; ".join(sorted(tb - ta)), after=""))
    if ta - tb: out.append(dict(base, change="UPF triggers added", before="", after="; ".join(sorted(ta - tb))))
    if removed: out.append(dict(base, change="Ingredients removed", before="; ".join(removed), after=""))
    if added: out.append(dict(base, change="Ingredients added", before="", after="; ".join(added)))
    if moved: out.append(dict(base, change="Ingredients moved (label position)", before="", after="; ".join(moved)))
    if prev_row.get("fop_detail") != dev_row.get("fop_detail") and dev_row.get("fop_detail"):
        out.append(dict(base, change="FOP detail", before=prev_row.get("fop_detail", ""), after=dev_row.get("fop_detail", "")))
    if not out: out.append(dict(base, change="No change found", before="", after=""))
    return out
