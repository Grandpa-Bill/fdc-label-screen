"""Ingredient and nutrient screens beyond UPF: gluten, vegan, kosher, halal, and the proposed FDA
front-of-package (FOP) Nutrition Info box.

FDC records carry no certification or claim fields, so gluten, vegan, kosher and halal are SCREENS of the
ingredient list. They can rule a product out, or say it has no blocking ingredient; they can never certify.
Every result is one of:
  "no"                     a blocking ingredient is listed
  "check"                  an ingredient whose source or status the label doesn't settle
  "eligible (unverified)"  nothing blocking found; certification / testing still needed
  "labelled ..."           the product description itself makes the claim (still unverified here)
"""
import json, os, re

_CERT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "certified_ingredients.json")


def _load_certified():
    """{screen: [(compiled pattern, 'Supplier product (certifier)')]} from data/certified_ingredients.json."""
    out = {}
    try:
        for ing in json.load(open(_CERT_FILE)).get("ingredients", []):
            names = [n for n in ing.get("label_names", []) if n and "[INSERT" not in n.upper()]
            if not names: continue
            rx = re.compile("|".join(re.escape(n.upper()) for n in names))
            for screen, body in (ing.get("certifications") or {}).items():
                out.setdefault(screen, []).append((rx, f"{ing.get('product', '')} ({body})"))
    except FileNotFoundError:
        pass
    return out


CERTIFIED = _load_certified()


def _strip_certified(text, screen):
    """Remove certified ingredients from the text for one screen; return (text, [notes])."""
    notes = []
    for rx, label in CERTIFIED.get(screen, []):
        if rx.search(text):
            text = rx.sub(" ", text); notes.append(f"certified ingredient: {label}")
    return text, notes

W = r"(?<![A-Z])"; E = r"(?![A-Z])"


def _rx(words):
    return re.compile(W + "(" + "|".join(words) + ")" + E)


def _first(rx, text):
    m = rx.search(text)
    return m.group(0) if m else ""


def _neg_ok(text, m):
    """Ignore matches like 'GLUTEN-FREE OATS' or 'WHEAT-FREE'."""
    return bool(re.search(re.escape(m) + r"[- ]FREE", text))


# ---------------------------------------------------------------- label wording that misleads a word search
PLANT = r"(?:VEGAN|PLANT[- ]BASED|DAIRY[- ]FREE|NON[- ]DAIRY|VEGETARIAN|MEATLESS|SOY)"
# Phrases that contain a trigger word but are not that ingredient, and the reverse (GOAT MILK contains OAT MILK).
REWRITE = [(re.compile(W + p + E), r) for p, r in [
    (r"(?:OYSTER|LOBSTER) MUSHROOMS?", "MUSHROOM"), (r"OYSTER CRACKERS?", "CRACKERS"), (r"CRAB ?APPLES?", "APPLE"),
    (r"COCONUT MEAT", "COCONUT"), (r"BUTTER LETTUCE", "LETTUCE"), (r"GELATINE", "GELATIN"),
    (r"GOATS?'?S? (?:MILK|CHEESE|BUTTER|CREAM|YOGURT)", "MILK"),
    (r"(?:CACAO|SUNFLOWER|SUN|SEED|KERNEL|APPLE|PUMPKIN|SESAME|MANGO|PISTACHIO|HAZELNUT|WALNUT|PECAN|MACADAMIA|COOKIE) BUTTER", "PLANT SPREAD"),
    (r"(?:HEMP|FLAX|PISTACHIO|MACADAMIA|HAZELNUT|WALNUT|PECAN|PLANT|BANANA) ?MILK", "PLANT DRINK"),
    (PLANT + r" (?:[A-Z]+ )?(?:BUTTER|MILK|CREAM|CHEESE|YOGURT|CHICKEN|BEEF|HAM|BACON|CHORIZO|PEPPERONI|MEAT|EGGS?)", "PLANT FOOD"),
    (r"(?:IMITATION|ARTIFICIAL) BACON(?: BITS?)?", "ARTIFICIAL FLAVOR"),
    (r"(TURKEY|BEEF|CHICKEN) (?:BACON|HAM|PEPPERONI|SALAMI|CHORIZO)", r"\1"),
]]
REWRITE_HALAL = [(re.compile(W + p + E), r) for p, r in [
    (r"(?:ROOT|GINGER|BIRCH) BEER", "SODA"), (r"BEER NUTS", "NUTS"),
    (r"BOURBON VANILLA", "VANILLA"), (r"MADAGASCAR BOURBON", "MADAGASCAR"),
    (r"(?:SHERRY|ALCOHOL|CHAMPAGNE|BEER) VINEGAR", "VINEGAR"), (r"(?:NO|WITHOUT) ALCOHOL", ""),
    (r"(?:CETYL|STEARYL|BENZYL) ALCOHOL", ""),
]]
# Remove only the "-free" word, so LACTOSE-FREE MILK still counts as milk.
NEGATED = re.compile(W + r"(?:LACTOSE|DAIRY|MILK|CASEIN|WHEY|EGG|HONEY|GELATIN|PORK|MEAT|FISH|WHEAT|RYE|BARLEY)[- ]FREE" + E)
# "May contain" and shared-facility statements are warnings, not ingredients. "May contain one or more of the
# following oils" is an ingredient statement, so it is left alone.
WARNING = re.compile(r"(?:MAY (?:ALSO )?CONTAIN(?! (?:ONE|SOME|ANY|EITHER|A BLEND|PITS?|SULFITES))[^.]*"
                     r"|(?:MADE|PRODUCED|PACKED|PACKAGED|PROCESSED|MANUFACTURED|PREPARED)[^.]*(?:FACILITY|EQUIPMENT|PLANT THAT|MACHINERY)[^.]*"
                     r"|(?:SHARED|SAME) (?:EQUIPMENT|FACILITY)[^.]*|TRACES? OF[^.]*)")

_FISH = [r"SARDINES?", "HERRING", "MACKEREL", "COD", "TILAPIA", "HADDOCK", "POLLOCK", "TROUT", "HALIBUT", "SNAPPER", "MAHI", "ROE",
         "CAVIAR", "SURIMI", "BONITO"]
_SHELLFISH = [r"PRAWNS?", r"SCALLOPS?", r"MUSSELS?", "SQUID", "CALAMARI", "OCTOPUS", "CRAWFISH", "CRAYFISH", r"LANGOSTINOS?", "KRILL", "ESCARGOT"]
_MEATS = [r"SAUSAGES?", "DUCK", "BISON", "VENISON", "GOAT MEAT", "RABBIT", "LIVER", "SUET", "PROSCIUTTO", "PANCETTA", "PEPPERONI", "SALAMI",
          "CHORIZO", "BOLOGNA", "MORTADELLA", "PASTRAMI", "T-BONE", r"RIB-?EYE", "SIRLOIN", "BRISKET",
          r"STEAK(?! (?:SEASONING|SAUCE|SPICE|FRIES|RUB|FLAVOU?R|CUT))"]
_DAIRY = [r"CASEINATES?", "MILKFAT", "BUTTERFAT", r"BUTTER ?OIL", "KEFIR", "PARMESAN", "MOZZARELLA", "CHEDDAR", "RICOTTA", "PANEER",
          "MASCARPONE", "QUESO", "LACTALBUMIN", "SOUR CREAM", "CUSTARD", "DULCE DE LECHE"]
MORE_ANIMAL = _rx(_FISH + _SHELLFISH + _MEATS + _DAIRY + ["RENNET", "PEPSIN"])
MORE_NOT_KOSHER = _rx(_SHELLFISH + ["ALLIGATOR", r"FROG LEGS?", "KANGAROO"])
MORE_KOSHER_CHECK = _rx(_MEATS + ["SURIMI", "ROE", "CAVIAR", "PEPSIN", "CHEESE", "WHEY"])
MORE_NOT_HALAL = _rx(["CHAMPAGNE", "TEQUILA", "MEZCAL", "MARSALA", "CHARDONNAY", "CABERNET", "MERLOT", "KIRSCH", "AMARETTO", "VERMOUTH",
                      "ALLIGATOR", "MORTADELLA"])
MORE_HALAL_CHECK = _rx(_MEATS + ["PEPSIN", "SURIMI"])


def _plain(text, *rules):
    for group in rules:
        for rx, r in group: text = rx.sub(r, text)
    return NEGATED.sub(" ", text)


def _stricter(res, text, no, check=None):
    """Second look with the longer lists. It can only make a result stricter."""
    if res[0] == "no": return res
    n = _first(no, text)
    if n: return ("no", n)
    c = _first(check, text) if check and res[0] != "check" else ""
    return ("check", f"{c}: source not stated") if c else res


def _with_warnings(rule, text, description=""):
    """Judge the ingredients without may-contain statements; a problem found only in one gives 'check'."""
    bare = WARNING.sub(" ", text)
    res = rule(bare, description)
    if bare != text and res[0] not in ("no", "check"):
        w = rule(text, description)
        if w[0] in ("no", "check"): return ("check", f"only in a may-contain or shared-facility warning: {w[1]}")
    return res


# ---------------------------------------------------------------- gluten (21 CFR 101.91)
GLUTEN_GRAINS = _rx([r"WHEAT", r"DURUM", r"SEMOLINA", r"SPELT", r"KAMUT", r"FARRO", r"EINKORN", r"EMMER", r"TRITICALE",
                     r"BARLEY", r"RYE", r"MALT(ED)?( BARLEY| EXTRACT| SYRUP| VINEGAR| FLAVOU?R)?", r"BREWER'?S YEAST",
                     r"COUSCOUS", r"BULGUR", r"SEITAN", r"WHEAT GLUTEN", r"VITAL WHEAT GLUTEN", r"GRAHAM", r"PANKO",
                     r"ENRICHED FLOUR", r"BLEACHED FLOUR", r"UNBLEACHED FLOUR", r"ALL[- ]PURPOSE FLOUR", r"BREAD ?CRUMBS?",
                     r"CRACKER MEAL", r"FARINA", r"ORZO"])
GLUTEN_CHECK = _rx([r"OATS?", r"OAT FLOUR", r"OATMEAL", r"WHEAT STARCH", r"MODIFIED WHEAT STARCH", r"SOY SAUCE", r"TAMARI",
                    r"MALTODEXTRIN \(WHEAT\)", r"DEXTRIN", r"HYDROLYZED WHEAT"])
GF_CLAIM = re.compile(r"GLUTEN[- ]FREE|NO GLUTEN", re.I)


def gluten(text, description=""):
    return _with_warnings(_gluten, text, description)


def _gluten(text, description=""):
    text = NEGATED.sub(" ", text)
    if GF_CLAIM.search(description or ""):
        g = _first(GLUTEN_GRAINS, text)
        return ("check", f"labelled gluten-free but lists {g}") if g and not _neg_ok(text, g) else ("labelled gluten-free", "")
    g = _first(GLUTEN_GRAINS, text)
    if g and not _neg_ok(text, g):
        if g in ("WHEAT STARCH",): return ("check", g)
        return ("no", g)
    c = _first(GLUTEN_CHECK, re.sub(r"(CERTIFIED )?GLUTEN[- ]FREE (WHOLE GRAIN )?(ROLLED )?OATS?( FLOUR)?", " ", text))
    if c and not _neg_ok(text, c): return ("check", c + (" (oats: gluten-free only if tested <20 ppm)" if "OAT" in c else ""))
    return ("eligible (unverified)", "needs <20 ppm testing to claim gluten-free")


# ---------------------------------------------------------------- vegan
ANIMAL = _rx([r"MEALWORMS?", r"CRICKETS?", r"CRICKET (FLOUR|POWDER|PROTEIN)", r"INSECTS?", r"BLACK SOLDIER FLY", r"LARVAE", r"GRASSHOPPERS?", r"CHAPULINES", r"MILK", r"BUTTER(MILK)?", r"CREAM", r"CHEESE", r"WHEY", r"CASEIN(ATE)?", r"(SODIUM|CALCIUM) CASEINATE", r"LACTOSE",
              r"YOGU?RT", r"GHEE", r"EGGS?", r"EGG (WHITES?|YOLKS?)", r"ALBUMEN", r"HONEY", r"GELATIN", r"COLLAGEN",
              r"BEEF", r"PORK", r"CHICKEN", r"TURKEY", r"LAMB", r"VEAL", r"BACON", r"HAM", r"LARD", r"TALLOW", r"BONE BROTH",
              r"\w*FISH", r"ANCHOV(Y|IES)", r"TUNA", r"SALMON", r"SHRIMP", r"CRAB", r"LOBSTER", r"CLAMS?", r"OYSTERS?",
              r"CARMINE", r"COCHINEAL", r"SHELLAC", r"CONFECTIONER'?S GLAZE", r"BEESWAX", r"LANOLIN", r"ISINGLASS",
              r"WORCESTERSHIRE", r"MEAT", r"POULTRY", r"STOCK \((BEEF|CHICKEN)", r"ROYAL JELLY"])
VEGAN_CHECK = _rx([r"NATURAL FLAVOU?RS?", r"VITAMIN D3", r"MONO-? ?AND DIGLYCERIDES", r"L-?CYSTEINE", r"LACTIC ACID",
                   r"ENZYMES?", r"OMEGA-?3", r"STEARIC ACID", r"GLYCERIN", r"CHOLECALCIFEROL"])
NONDAIRY = re.compile(r"(COCONUT|OAT|ALMOND|SOY|RICE|CASHEW|PEA|NUT|SHEA|COCOA|PEANUT) (MILK|CREAM|BUTTER|CHEESE|YOGU?RT)|"
                      r"CREAM OF TARTAR|BUTTERNUT|BUTTER BEANS?|FISH SAUCE-FREE|EGGPLANT|MILK THISTLE|CREAMED CORN|ICE CREAM SANDWICH", re.I)


def vegan(text):
    return _with_warnings(_vegan, text)


def _vegan(text, description=""):
    text = _plain(text, REWRITE)
    return _stricter(_vegan_rules(text), NONDAIRY.sub(" ", text), MORE_ANIMAL)


def _vegan_rules(text):
    t = NONDAIRY.sub(" ", text)
    a = _first(ANIMAL, t)
    if a and not _neg_ok(t, a): return ("no", a)
    c = _first(VEGAN_CHECK, t)
    if c: return ("check", c + " (source not stated)")
    sug = re.search(W + r"(CANE |BROWN |POWDERED )?SUGAR" + E, t) and not re.search(r"ORGANIC (CANE )?SUGAR|BEET SUGAR|COCONUT SUGAR", t)
    return ("eligible (unverified)", "sugar may be bone-char refined; strict vegans check" if sug else "")


# ---------------------------------------------------------------- kosher (screen only; certification required)
NOT_KOSHER = _rx([r"MEALWORMS?", r"CRICKETS?", r"CRICKET (FLOUR|POWDER|PROTEIN)", r"INSECTS?", r"BLACK SOLDIER FLY", r"LARVAE", r"GRASSHOPPERS?", r"CHAPULINES", r"PORK", r"BACON", r"HAM", r"LARD", r"PROSCIUTTO", r"PANCETTA", r"PEPPERONI", r"CHORIZO",
                  r"SHRIMP", r"PRAWNS?", r"CRAB", r"LOBSTER", r"CRAWFISH", r"CLAMS?", r"OYSTERS?", r"MUSSELS?", r"SCALLOPS?",
                  r"SQUID", r"CALAMARI", r"OCTOPUS", r"CATFISH", r"EELS?", r"SHARK", r"SWORDFISH", r"MONKFISH", r"STURGEON",
                  r"CARMINE", r"COCHINEAL", r"RABBIT", r"SNAILS?", r"ESCARGOT"])
MEAT = _rx([r"BEEF", r"CHICKEN", r"TURKEY", r"LAMB", r"VEAL", r"DUCK", r"MEAT", r"POULTRY", r"GELATIN"])
DAIRY = _rx([r"MILK", r"BUTTER", r"CREAM", r"CHEESE", r"WHEY", r"CASEIN", r"LACTOSE", r"YOGU?RT"])
GRAPE = _rx([r"WINE", r"GRAPE JUICE( CONCENTRATE)?", r"GRAPE MUST", r"GRAPE ?SEED", r"GRAPE SKIN", r"GRAPE POMACE", r"POMACE",
             r"GRAPES?", r"RAISINS?", r"BRANDY", r"COGNAC", r"BALSAMIC", r"CREAM OF TARTAR", r"TARTARIC ACID", r"ENOCIANINA",
             r"GRAPE SKIN EXTRACT"])
KOSHER_CHECK = _rx([r"GELATIN", r"NATURAL FLAVOU?RS?", r"GLYCERIN", r"MONO-? ?AND DIGLYCERIDES", r"STEARIC ACID",
                    r"L-?CYSTEINE", r"ENZYMES?", r"RENNET", r"SHELLAC", r"CONFECTIONER'?S GLAZE"])
KOSHER_CLAIM = re.compile(r"\bKOSHER\b", re.I)
KOSHER_STYLE = re.compile(r"DILL|PICKLE|GHERKIN|SPEARS|\bSALT\b|STYLE|CHIPS", re.I)   # a style of pickle or salt, not a claim


def kosher(text, description=""):
    text, cert = _strip_certified(text, "kosher")
    res = _with_warnings(_kosher, text, description)
    return (res[0], "; ".join(filter(None, [res[1]] + cert)))


def _kosher(text, description=""):
    text = _plain(text, REWRITE)
    return _stricter(_kosher_rules(text, description), text, MORE_NOT_KOSHER, MORE_KOSHER_CHECK)


def _kosher_rules(text, description=""):
    t = NONDAIRY.sub(" ", text)
    n = _first(NOT_KOSHER, t)
    if n: return ("no", n)
    m, d = _first(MEAT, t), _first(DAIRY, t)
    if m and d and m != "GELATIN": return ("no", f"meat and dairy together ({m} + {d})")
    g = _first(GRAPE, text)
    if g: return ("check", f"{g}: grape products need kosher supervision")
    if m: return ("check", f"{m}: needs kosher slaughter / source")
    c = _first(KOSHER_CHECK, t)
    if c: return ("check", f"{c}: source not stated")
    if KOSHER_CLAIM.search(description or "") and not KOSHER_STYLE.search(description): return ("labelled kosher", "")
    return ("eligible (unverified)", "needs certification")


# ---------------------------------------------------------------- halal (screen only; certification required)
NOT_HALAL = _rx([r"PORK", r"BACON", r"HAM", r"LARD", r"PROSCIUTTO", r"PANCETTA", r"PEPPERONI", r"CHORIZO", r"SALAMI",
                 r"WINE", r"BEER", r"ALE", r"RUM", r"BRANDY", r"BOURBON", r"WHISKE?Y", r"VODKA", r"SAKE", r"MIRIN", r"LIQUEUR",
                 r"SHERRY", r"COGNAC", r"ALCOHOL", r"ETHANOL"])
HALAL_OK = re.compile(r"WINE VINEGAR|SUGAR ALCOHOL|ALCOHOL[- ]FREE|NON[- ]ALCOHOLIC|DEALCOHOLI[SZ]ED|GINGER ALE", re.I)
HALAL_CHECK = _rx([r"MEALWORMS?", r"CRICKETS?", r"CRICKET (FLOUR|POWDER|PROTEIN)", r"INSECTS?", r"BLACK SOLDIER FLY", r"LARVAE", r"GRASSHOPPERS?", r"CHAPULINES", r"GELATIN", r"BEEF", r"CHICKEN", r"TURKEY", r"LAMB", r"VEAL", r"DUCK", r"MEAT", r"POULTRY", r"BROTH", r"STOCK",
                   r"VANILLA EXTRACT", r"NATURAL FLAVOU?RS?", r"ARTIFICIAL FLAVOU?RS?", r"CARMINE", r"COCHINEAL",
                   r"L-?CYSTEINE", r"RENNET", r"ENZYMES?", r"MONO-? ?AND DIGLYCERIDES", r"GLYCERIN", r"STEARIC ACID",
                   r"WHEY", r"CHEESE", r"SOY SAUCE", r"FERMENTED"])
HALAL_CLAIM = re.compile(r"\bHALAL\b", re.I)


def halal(text, description=""):
    text, cert = _strip_certified(text, "halal")
    res = _with_warnings(_halal, text, description)
    return (res[0], "; ".join(filter(None, [res[1]] + cert)))


def _halal(text, description=""):
    text = _plain(text, REWRITE, REWRITE_HALAL)
    return _stricter(_halal_rules(text, description), text, MORE_NOT_HALAL, MORE_HALAL_CHECK)


def _halal_rules(text, description=""):
    t = HALAL_OK.sub(" ", text)
    n = _first(NOT_HALAL, t)
    if n: return ("no", n)
    c = _first(HALAL_CHECK, t)
    if c:
        why = {"VANILLA EXTRACT": "usually made with alcohol", "SOY SAUCE": "may contain alcohol",
               "FERMENTED": "check residual alcohol", "WHEY": "rennet source", "CHEESE": "rennet source"}.get(c, "source not stated")
        if c in ("BEEF", "CHICKEN", "TURKEY", "LAMB", "VEAL", "DUCK", "MEAT", "POULTRY", "BROTH", "STOCK"): why = "needs halal slaughter"
        return ("check", f"{c}: {why}")
    if HALAL_CLAIM.search(description or ""): return ("labelled halal", "")
    return ("eligible (unverified)", "needs certification")


# ---------------------------------------------------------------- FOP Nutrition Info box (proposed, Jan 16 2025)
# Levels by %DV per labelled serving: Low <= 5%, Med 6-19%, High >= 20%. DVs: sat fat 20 g, sodium 2,300 mg,
# added sugars 50 g. Proposed rule (docket FDA-2024-N-2910), not final as of Dec 2026.
DV = {"saturated fat": (1258, ["fatty acids, total saturated", "saturated"], 20.0),
      "sodium": (1093, ["sodium"], 2300.0),
      "added sugars": (1235, ["sugars, added", "added sugar"], 50.0)}


SWEET = re.compile(W + r"(SUGAR|SYRUP|HONEY|MOLASSES|AGAVE|DEXTROSE|FRUCTOSE|GLUCOSE|SUCROSE|MALTOSE|JUICE CONCENTRATE|NECTAR)" + E)


def _level(pct):
    return "Low" if pct <= 5 else ("High" if pct >= 20 else "Med")


def fop(food, nutrient_fn):
    """Return (summary, detail). summary is e.g. 'High: sodium' or 'no High' or 'not checked'."""
    unit = (food.get("servingSizeUnit") or "").upper()
    serv = food.get("servingSize")
    if not serv or unit not in ("G", "GRM", "ML", "MLT"):
        return ("not checked", "no gram/ml serving size")
    parts, highs = [], []
    for name, (nid, names, dv) in DV.items():
        v = nutrient_fn(food, {nid}, names)
        if v is None and name == "added sugars" and not SWEET.search((food.get("ingredients") or "").upper()):
            v = 0.0   # no sweetener listed -> no added sugars
        if v is None:
            parts.append(f"{name}: n/a"); continue
        pct = v * float(serv) / 100 / dv * 100
        lv = _level(round(pct))
        parts.append(f"{name}: {lv} ({round(pct)}% DV)")
        if lv == "High": highs.append(name)
    missing = [p.split(":")[0] for p in parts if "n/a" in p]
    if highs: summary = "High: " + ", ".join(highs)
    elif len(missing) == 3: summary = "not checked"
    elif missing: summary = "no High (missing: " + ", ".join(missing) + ")"
    else: summary = "no High"
    return (summary, "; ".join(parts))
