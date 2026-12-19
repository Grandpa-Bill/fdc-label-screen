#!/usr/bin/env python3
"""Check branded foods against the proposed US "ultra-processed food" (UPF) research definition,
using the built-in copy of USDA FoodData Central (FDC) first, and the live USDA API for the rest.

Definition: HHS/USDA proposed research definition, Dec 2, 2026 (docket FDA-2025-N-1793).
Exact text and the category questions: references/upf-definition-2026-12-02.md
  UPF = a processed food that
   (a) contains a certified color (21 CFR 74) or a nonnutritive sweetener (21 CFR 170.3(o)(19)); or
   (b) contains a chemical preservative (21 CFR 101.22(a)(5)) or an added ingredient with a
       170.3(o) technical effect that imparts sweetness, flavor, or texture,
   (c) unless, for (b) only: infant formula / medical food, meets "healthy" (21 CFR 101.65),
       a whole food or combination of whole foods, or a single-ingredient food.

Commands
  owners  kraft                      alias search: list brand-owner spellings that match, with SKU counts
  alias   "Kraft Heinz" "Kraft Heinz Foods Company" "Kraft Foods Inc." ...   save confirmed spellings
  alias   --list                     show saved companies and their spellings
  brand   "Kraft Heinz"              pull + classify all SKUs for a saved company (all its spellings),
  brand   "Kraft Heinz Foods Company" [--owner "Kraft Foods Inc." ...]   ...or for exact spellings
  upc     0021000080434 [more UPCs]  pull + classify specific products
  text    "SUGAR, WATER, XANTHAN GUM" classify one ingredient list (no API call)

Products in development (not in FDC yet) - runs locally, nothing is uploaded:
  template dev_skus.xlsx              write an Excel template to fill in
  map      their_list.xls --out dev_skus.xlsx [--set "Their header=field"]
                                      read any .xls/.xlsx/.csv list, propose a column mapping, fill the template
  local    dev_skus.xlsx --out dev_screen.xlsx [--fdc-json dev_fdc.json]
                                      convert the list to FDC records and run every screen on it
           add --match-fdc --owner "Saved company"   find each product's previous version in FDC
                                      (most development SKUs are reformulations) and report what changed

Where products come from: a copy of USDA's branded foods ships with the tool and is set up on first use (no key, no limits).
Anything not found there is looked up live. --live skips it and gets current labels. FDC_LOCAL_DB or ~/.fdc_local_db can
name your own database instead. brand "Kraft Heinz" and brand "Cheerios" work without a saved alias; check the matches shown.

Options  --out FILE.xlsx   --live   --max-pages N   --contact "TEXT" (adds a Contact line to the report; off by default)
API key (live lookups only): read from the FDC_API_KEY environment variable or the file ~/.fdc_key, never from the command line.
Free API key: https://fdc.nal.usda.gov/api-key-signup.html  (DEMO_KEY works for a few calls only)
Rate limit: 1,000 requests/hour per key; 200 foods per request. Results are cached in ~/.fdc_upf_cache.db.

Results are a screening aid, not a legal determination. Labels in FDC are as submitted by brand
owners and may be out of date. The "healthy" exclusion is not evaluated (needs a nutrient check).
"""
import argparse, json, os, re, sqlite3, sys, time, urllib.parse, urllib.request, datetime, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import label_screens as LS
import local_db as LDB
import dev_skus as DEV
import mapper as MAP
import reformulation as REF

API = "https://api.nal.usda.gov/fdc/v1/foods/search"
CACHE = os.path.expanduser("~/.fdc_upf_cache.db")
ALIASES = os.path.expanduser("~/.fdc_upf_aliases.json")   # company -> confirmed brand-owner spellings
CACHE_DAYS = 7

# ---------------------------------------------------------------- ingredient rules
# Each rule: (tag, test, pattern). test "a" = prong (a); "b" = prong (b); "b_carve" = a (b) trigger the
# departments asked about exempting ("natural herbs, seeds, spices, seasonings, blends, extracts,
# and flavorings"). Patterns run on the upper-cased full ingredient text, sub-ingredients included.
W = r"(?<![A-Z])"; E = r"(?![A-Z])"
RULES = [
    # (a) certified colors (FD&C / batch-certified) and their lakes
    ("certified color", "a", W + r"(FD&C|FD ?& ?C|FDC)\s*(RED|YELLOW|BLUE|GREEN)"),
    ("certified color", "a", W + r"(RED|YELLOW|BLUE|GREEN)\s*(NO\.?\s*)?(3|5|6|40|1|2)\b(\s*LAKE)?"),
    ("certified color", "a", W + r"(ALLURA RED|TARTRAZINE|SUNSET YELLOW|BRILLIANT BLUE|INDIGO ?TINE|ERYTHROSINE|FAST GREEN|CITRUS RED|ORANGE B)" + E),
    ("certified color", "a", W + r"ARTIFICIAL COLOU?RS?" + E),
    # (a) nonnutritive sweeteners
    ("nonnutritive sweetener", "a", W + r"(SUCRALOSE|ASPARTAME|ACESULFAME|ACE-?K|SACCHARIN|NEOTAME|ADVANTAME|CYCLAMATE)" + E),
    ("nonnutritive sweetener", "a", W + r"(STEVIA|STEVIOL|REBAUDIOSIDE|REB[ -]?[AM]|MONK ?FRUIT|LUO HAN GUO|SIRAITIA|THAUMATIN|BRAZZEIN)"),
    # (b) chemical preservatives
    ("chemical preservative", "b", W + r"(SODIUM|POTASSIUM|CALCIUM)\s+(BENZOATE|SORBATE|PROPIONATE)" + E),
    ("chemical preservative", "b", W + r"(BENZOIC|SORBIC|PROPIONIC)\s+ACID" + E),
    ("chemical preservative", "b", W + r"(BHA|BHT|TBHQ|PROPYL GALLATE|ETHOXYQUIN|EDTA|ETHYLENEDIAMINETETRAACETIC)" + E),
    ("chemical preservative", "b", W + r"(SODIUM|POTASSIUM)\s+(NITRITE|NITRATE|BISULFITE|METABISULFITE|SULFITE)" + E),
    ("chemical preservative", "b", W + r"(SULFUR DIOXIDE|NATAMYCIN|NISIN|SODIUM DIACETATE|SODIUM ERYTHORBATE|LAURIC ARGINATE)" + E),
    ("chemical preservative", "b", r"(TO PRESERVE|AS A PRESERVATIVE|PRESERVATIVES?\)|PRESERVE FRESHNESS|PROTECT FLAVOU?R|RETAIN COLOU?R|MOLD INHIBITOR|MOULD INHIBITOR)"),
    # (b) sweeteners (nutritive count too: 170.3(o)(21) is a technical effect that imparts sweetness)
    ("added sweetener", "b", W + r"(SUGAR|CANE SUGAR|BROWN SUGAR|INVERT SUGAR|POWDERED SUGAR)" + E),
    ("added sweetener", "b", W + r"(CORN SYRUP|GLUCOSE SYRUP|RICE SYRUP|TAPIOCA SYRUP|MALT SYRUP|CANE SYRUP|SYRUP SOLIDS|FRUCTOSE|DEXTROSE|GLUCOSE|SUCROSE|MALTOSE|TREHALOSE|ALLULOSE|TAGATOSE|MOLASSES|HONEY|AGAVE|MAPLE SYRUP|EVAPORATED CANE JUICE|ISOMALTULOSE)" + E),
    ("added sweetener", "b", W + r"(SORBITOL|MALTITOL|XYLITOL|ERYTHRITOL|MANNITOL|ISOMALT|LACTITOL|POLYDEXTROSE)" + E),
    # (b) flavor and flavor enhancers
    ("artificial flavor", "b", W + r"ARTIFICIAL(LY)?\s+FLAVOU?R"),
    ("flavor enhancer", "b", W + r"(MONOSODIUM GLUTAMATE|MSG|DISODIUM (INOSINATE|GUANYLATE)|YEAST EXTRACT|AUTOLYZED YEAST|HYDROLYZED (VEGETABLE|SOY|CORN|WHEAT) PROTEIN)" + E),
    ("natural flavor", "b_carve", W + r"(NATURAL\s+(AND ARTIFICIAL\s+)?FLAVOU?R|FLAVOU?RINGS?|SMOKE FLAVOU?R|NATURAL\s+\w+\s+FLAVOU?R)"),
    ("spice/herb extract", "b_carve", W + r"(SPICE EXTRACTIVES?|OLEORESIN|ROSEMARY EXTRACT|VANILLA EXTRACT)" + E),
    # (b) texture: emulsifiers, stabilizers, thickeners, texturizers, firming agents
    ("emulsifier", "b", W + r"(LECITHIN|MONO-? ?AND DIGLYCERIDES|MONOGLYCERIDES|DIGLYCERIDES|POLYSORBATE|SORBITAN|DATEM|SODIUM STEAROYL LACTYLATE|CALCIUM STEAROYL|POLYGLYCEROL|SUCROSE ESTERS|PROPYLENE GLYCOL)" + E),
    ("gum/stabilizer/thickener", "b", W + r"(XANTHAN|GUAR|CAROB BEAN|LOCUST BEAN|GELLAN|ACACIA|GUM ARABIC|TARA|KONJAC|CELLULOSE GUM|CARBOXYMETHYL|METHYLCELLULOSE|MICROCRYSTALLINE CELLULOSE|CARRAGEENAN|AGAR|ALGIN|PECTIN|GELATIN)" + E),
    ("modified starch", "b", W + r"(MODIFIED\s*(FOOD|CORN|TAPIOCA|POTATO|WHEAT|RICE)?\s*STARCH|FOOD STARCH-MODIFIED|STARCH,? MODIFIED|MALTODEXTRIN)" + E),
    ("texturizer/firming agent", "b", W + r"((SODIUM|POTASSIUM|CALCIUM|ALUMINUM)\s+(ACID\s+)?\w*PHOSPHATES?|\w*PYROPHOSPHATE|\w*POLYPHOSPHATES?|HEXAMETAPHOSPHATE|CALCIUM CHLORIDE|SODIUM CITRATE|TRANSGLUTAMINASE)" + E),
]
RULES = [(t, k, re.compile(p)) for t, k, p in RULES]

TOOL = "FDC Label Screen v1.4.1 (github.com/Grandpa-Bill/fdc-label-screen), developed by Bill Broddy, founder of Crush Dynamics"
DEF_VERSION = "HHS-USDA-UPF-proposed-2026-12-02"
DEF_SOURCE = "HHS/USDA Proposed Research Definition of Ultra-Processed Food, released Dec 2 2026, docket FDA-2025-N-1793"

INFANT_MEDICAL = re.compile(r"\b(INFANT FORMULA|BABY FORMULA|MEDICAL FOOD)\b", re.I)
REFORMULATION_TARGETS = {"chemical preservative", "gum/stabilizer/thickener", "modified starch"}  # indicative only


def split_top(ingredients):
    """Top-level ingredients, ignoring commas inside parentheses/brackets."""
    out, depth, cur = [], 0, ""
    for ch in ingredients:
        if ch in "([{": depth += 1
        if ch in ")]}": depth = max(0, depth - 1)
        if ch in ",;" and depth == 0:
            if cur.strip(): out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip(): out.append(cur.strip(" ."))
    return [re.sub(r"^(INGREDIENTS?:|CONTAINS 2% OR LESS OF:?|LESS THAN 2% OF:?)\s*", "", x, flags=re.I) for x in out]


def classify(ingredients, category="", description="", food=None):
    """Return dict: upf_as_written, upf_with_carveouts (natural additives), upf_all_carveouts, triggers."""
    text = (ingredients or "").upper()
    if not text.strip():
        return {"status": "no ingredient list", "upf_as_written": "", "upf_with_carveouts": "", "upf_all_carveouts": "", "carve_category": "",
                "test_a": "", "test_b": "", "carve_only": "", "excluded": "", "reformulation_candidate": "", "n_ingredients": 0}
    hits = collections.OrderedDict()
    for tag, test, rx in RULES:
        m = rx.search(text)
        if m and tag not in hits:
            hits[tag] = (test, m.group(0).strip(" ,()"))
    a = [f"{t}: {m}" for t, (k, m) in hits.items() if k == "a"]
    b = [f"{t}: {m}" for t, (k, m) in hits.items() if k == "b"]
    bc = [f"{t}: {m}" for t, (k, m) in hits.items() if k == "b_carve"]
    tops = split_top(text)
    excluded = ""
    if INFANT_MEDICAL.search(f"{category} {description}"):
        excluded = "infant formula / medical food (check)"
    elif len(tops) == 1 and not a and not b:
        excluded = "single-ingredient food"
    upf_written = bool(a) or (bool(b or bc) and not excluded)
    upf_carve = bool(a) or (bool(b) and not excluded)
    b_tags = {t for t, (k, _) in hits.items() if k == "b"}
    cc = carve_category(food or {"foodCategory": category, "description": description}, text, tops, a, b_tags)
    upf_all = bool(a) or (bool(b) and not excluded and not cc)
    reform = (not a) and bool(b_tags) and b_tags <= REFORMULATION_TARGETS
    return {"status": "ok", "upf_as_written": "UPF" if upf_written else "not UPF",
            "upf_with_carveouts": "UPF" if upf_carve else "not UPF",
            "upf_all_carveouts": "UPF" if upf_all else "not UPF", "carve_category": cc,
            "test_a": "; ".join(a), "test_b": "; ".join(b), "carve_only": "; ".join(bc),
            "excluded": excluded, "reformulation_candidate": "yes" if reform else "",
            "n_ingredients": len(tops)}


# ---------------------------------------------------------------- proposed carve-outs (comment questions)
def nutrient(food, ids, names):
    """Value per 100 g from an FDC record (search API or bulk JSON shape), or None."""
    for n in food.get("foodNutrients") or []:
        nid = n.get("nutrientId") or (n.get("nutrient") or {}).get("id")
        nname = (n.get("nutrientName") or (n.get("nutrient") or {}).get("name") or "").lower()
        if nid in ids or any(x in nname for x in names):
            v = n.get("value", n.get("amount"))
            if isinstance(v, (int, float)): return float(v)
    return None


def only(tops, allowed):
    rx = re.compile(r"^(" + "|".join(allowed) + r")$")
    return all(rx.match(re.sub(r"[^A-Z ,&-]", "", t).strip()) for t in tops)


ORGANIC = r"(ORGANIC |RAW |DRY |DRIED |ROASTED |UNSALTED |SALTED |BLANCHED |SLICED |CHOPPED |WHOLE |PASTEURIZED |GRADE A |COOKED |FRESH )*"
SALT_WATER = ["WATER", "SALT", "SEA SALT"]
NUTS = ORGANIC + r"(PEANUTS?|ALMONDS?|CASHEWS?|WALNUTS?|PECANS?|PISTACHIOS?|HAZELNUTS?|FILBERTS?|MACADAMIA NUTS?|BRAZIL NUTS?|PINE NUTS?|COCONUT|TREE NUTS?|MIXED NUTS)"
LEGUMES = ORGANIC + r"(\w+ )?(BEANS?|LENTILS?|PEAS|CHICKPEAS|GARBANZO BEANS?|SPLIT PEAS)"
WHOLE_GRAIN = ORGANIC + r"((STONE GROUND )?WHOLE (GRAIN )?(WHEAT|DURUM WHEAT|DURUM|OAT|OATS|RYE|BARLEY|CORN|SPELT|SORGHUM|MILLET|KAMUT|EINKORN|EMMER)( DURUM)?( FLOUR| GRAIN| KERNELS)?|BROWN RICE|WILD RICE|OATS|ROLLED OATS|STEEL CUT OATS|QUINOA|BUCKWHEAT|MILLET|AMARANTH|SORGHUM|FARRO|BARLEY|BULGUR|TEFF|SPELT)"
OILS = ORGANIC + r"((EXTRA )?VIRGIN )?(\w+ )?(OIL|OLIVE OIL)"
CHEESE_OK = [ORGANIC + r"(MILK|CREAM|SKIM MILK|WHOLE MILK|GOAT MILK|SHEEP MILK|COWS MILK|PART-SKIM MILK)", r"(CHEESE )?CULTURES?", r"(BACTERIAL )?CULTURES?", "SALT", "SEA SALT", r"(MICROBIAL |ANIMAL )?ENZYMES?", "RENNET", r"VEGETABLE RENNET"]
MILK_OK = [ORGANIC + r"(MILK|SKIM MILK|NONFAT MILK|LOWFAT MILK|REDUCED FAT MILK|CREAM|GRADE A MILK)", r"VITAMIN [AD]\d?( PALMITATE)?", "VITAMIN D3", "VITAMIN A ACETATE"]
FRESH_CAT = re.compile(r"(PRE-PACKAGED FRUIT|FRUIT\b|VEGETABLES?|POULTRY|FISH|SEAFOOD|EGGS|MEAT|BEEF|PORK|LAMB)", re.I)


def carve_category(food, text, tops, a_hits, b_tags=()):
    """Which proposed carve-out category (comment question) a food falls in, or ''."""
    cat = (food.get("foodCategory") or food.get("brandedFoodCategory") or "").upper()
    if a_hits: return ""
    if "SUPPLEMENT" in cat: return "dietary supplement"
    if only(tops, CHEESE_OK) and ("CHEESE" in cat or "CHEESE" in (food.get("description") or "").upper()):
        return "cheese, no added ingredients"
    if "YOGURT" in cat or "YOGURT" in (food.get("description") or "").upper():
        added = nutrient(food, {1235}, ["sugars, added", "added sugar"])
        if added is None and "added sweetener" not in b_tags:
            added = 0.0   # no sweetener on the label -> no added sugar
        if added is not None and added * 1.70 <= 2.5:
            return "yogurt <= 2.5 g added sugar per 2/3 cup (170 g assumed)"
    if "MILK" in cat and only(tops, MILK_OK): return "fluid milk"
    if only(tops, [NUTS]):
        return "nuts / nut spread, nothing added"
    if only(tops, [OILS]): return "100 percent oil"
    if len(tops) == 1 and re.fullmatch(ORGANIC + r"(BUTTER|BEEF TALLOW|TALLOW|LARD|GHEE|CREAM)", tops[0]):
        return "single-ingredient fat"
    if only(tops, [WHOLE_GRAIN] + SALT_WATER) and any(re.search(WHOLE_GRAIN, t) for t in tops):
        return "whole grain / unrefined pasta"
    if only(tops, [LEGUMES] + SALT_WATER) and any(re.search(LEGUMES, t) for t in tops):
        na = nutrient(food, {1093}, ["sodium"])
        serv = food.get("servingSize") if (food.get("servingSizeUnit") or "").upper() in ("G", "GRM", "ML", "MLT") else None
        if na is not None and serv:
            return "legumes, sodium <= 10% DV" if na * float(serv) / 100 <= 230 else ""
        return "legumes (sodium not checked)"
    if FRESH_CAT.search(cat) and len(tops) <= 2 and not b_tags: return "fresh food"   # nothing added
    return ""


# ---------------------------------------------------------------- FDC API with cache and pacing
def get_key():
    if os.environ.get("FDC_API_KEY"): return os.environ["FDC_API_KEY"]
    p = os.path.expanduser("~/.fdc_key")
    if os.path.exists(p): return open(p).read().strip()
    print("No API key found; using DEMO_KEY (only a handful of calls per hour).\n"
          "Get a free key: https://fdc.nal.usda.gov/api-key-signup.html", file=sys.stderr)
    return "DEMO_KEY"


class FDC:
    def __init__(self, key):
        self.key = key
        self.db = sqlite3.connect(CACHE)
        self.db.execute("create table if not exists q(query text, page int, fetched real, body text, primary key(query, page))")

    def search(self, query, page=1, size=200):
        row = self.db.execute("select fetched, body from q where query=? and page=?", (query, page)).fetchone()
        if row and time.time() - row[0] < CACHE_DAYS * 86400:
            return json.loads(row[1])
        params = {"api_key": self.key, "dataType": "Branded", "pageSize": size, "pageNumber": page, "query": query}
        url = API + "?" + urllib.parse.urlencode(params)
        for attempt in range(8):
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    left = r.headers.get("X-RateLimit-Remaining")
                    body = r.read().decode()
                break
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    if self.key == "DEMO_KEY":
                        sys.exit("DEMO_KEY limit reached (a few calls per hour, shared by everyone on your network).\n"
                                 "Get a free personal key: https://fdc.nal.usda.gov/api-key-signup.html")
                    sys.exit("FDC rate limit reached (1,000 requests/hour per key). Wait an hour; cached pages stay valid.")
                # USDA's server answers 400 at random to good requests (9 of 20 in a test), so ask again quickly
                if attempt == 7 or (e.code != 400 and attempt == 3): raise
                time.sleep(0.5 if e.code == 400 else 2 * (attempt + 1))
        if left is not None and left.isdigit() and int(left) < 20:
            print(f"  note: only {left} API requests left this hour", file=sys.stderr)
        self.db.execute("insert or replace into q values (?,?,?,?)", (query, page, time.time(), body))
        self.db.commit()
        time.sleep(0.4)  # gentle pacing
        return json.loads(body)

    def pages(self, query, max_pages):
        first = self.search(query, 1)
        yield first
        total = min(first.get("totalPages", 1), max_pages)
        for p in range(2, total + 1):
            yield self.search(query, p)


def owners(fdc, word, max_pages, rounds=8):
    """Alias search. Round 1 samples the top results; each later round excludes the spellings
    already found (-brandOwner:"...") so rarer spellings surface. Returns (total, Counter)."""
    count, total, found = collections.Counter(), None, []
    for r in range(rounds):
        q = f"brandOwner:{word}" + "".join(f' -brandOwner:"{o}"' for o in found)
        before = set(count)
        for i, j in enumerate(fdc.pages(q, max_pages if r == 0 else 1)):
            total = j.get("totalHits") if total is None else total
            count.update(f.get("brandOwner", "") for f in j.get("foods", []))
        new = [o for o in count if o not in before]
        if not new or (r and set(new) <= set(found)):
            break
        found = list(count)
    return total, count


def load_aliases():
    try: return json.load(open(ALIASES))
    except Exception: return {}


def save_alias(company, spellings):
    d = load_aliases(); d[company] = sorted(set(spellings)); json.dump(d, open(ALIASES, "w"), indent=1)
    return d[company]


def resolve(names):
    """Expand saved company names into their brand-owner spellings."""
    d = {k.lower(): v for k, v in load_aliases().items()}
    out = []
    for n in names: out += d.get(n.lower(), [n])
    return list(dict.fromkeys(out))


def pull_owner(fdc, owner, max_pages):
    q = 'brandOwner:"%s"' % owner.replace('"', "")
    foods = []
    for j in fdc.pages(q, max_pages):
        foods += [f for f in j.get("foods", []) if (f.get("brandOwner") or "").strip().lower() == owner.strip().lower()]
    return foods


def pull_upc(fdc, upc):
    forms = LDB.barcode_forms(upc)                             # USDA matches leading zeros exactly, so ask for every form at once
    if not forms: return []
    j = fdc.search(f"gtinUpc:({' OR '.join(forms)})", 1, 50)
    return [f for f in j.get("foods", []) if LDB.digits(f.get("gtinUpc")) == LDB.digits(upc)]


NOTE = {"subsidiary": "   <- ownership not verified", "similar name": "   <- similar name, please check"}


class Lookup:
    """Products from the local database first, then live USDA for anything it doesn't have."""
    def __init__(self, live=False):
        self.local = None if live else LDB.open_default()
        self._fdc, self.used, self.problems, self.suggested, self.left_out = None, collections.Counter(), [], [], []

    @property
    def fdc(self):
        if self._fdc is None: self._fdc = FDC(get_key())      # only asks for a key when a live lookup is needed
        return self._fdc

    def _pull(self, what, local, live):
        got = local() if self.local else []
        if not got:
            if self.local: print(f"  {what}: not in the local database, checking USDA live", file=sys.stderr)
            try: got = [dict(f, recordSource="live USDA") for f in live()]
            except (SystemExit, OSError) as e:
                if not self.local: raise
                self.problems.append(f"{what}: not in the local database, and the live lookup failed ({str(e).splitlines()[0]})")
                print("  WARNING " + self.problems[-1], file=sys.stderr)
        self.used.update(f["recordSource"] for f in got)
        return got

    def owner(self, owner, max_pages):
        return self._pull(owner, lambda: self.local.by_owner(owner), lambda: pull_owner(self.fdc, owner, max_pages))

    def upc(self, upc):
        return self._pull(f"UPC {upc}", lambda: self.local.by_upc(upc), lambda: pull_upc(self.fdc, upc))

    def names(self, names, max_pages, owners=()):
        """All products for company or brand names. A saved alias wins; otherwise the local database's matches are used
        and printed for checking. `owners` are exact brand-owner spellings. Returns (products, what was searched)."""
        foods, searched, saved = [], [], {k.lower() for k in load_aliases()}
        def add(got, label): print(f"  {len(got):>6} SKUs  {label}"); foods.extend(got); searched.append(label)
        for n in names:
            hit = self.local.find(n) if self.local and n.lower() not in saved else None
            if not hit or not (hit["owners"] or hit["brands"] or hit["family"]):
                for o in resolve([n]): add(self.owner(o, max_pages), o)
                continue
            print(f"  '{n}' is not a saved company. Using these matches; please check them:")
            for o, basis, _ in hit["owners"]:
                got = self.local.by_company(o, hit["company"]); self.used.update(f["recordSource"] for f in got); add(got, o + NOTE.get(basis, ""))
            for b, _ in hit["brands"]:
                got = self.local.by_brand(b); self.used.update(f["recordSource"] for f in got)
                add(got, f"brand name: {b}" + ("   <- contains the name, please check" if hit["loose"] else ""))
            for b, o, _ in hit["family"]:
                got = self.local.by_brand(b, o); self.used.update(f["recordSource"] for f in got); add(got, f"brand name: {b} ({o})")
            if hit["similar"]:
                left = "; ".join(f"{o} ({k})" for o, k in hit["similar"][:6]) + (f"; and {len(hit['similar']) - 6} more" if len(hit["similar"]) > 6 else "")
                print(f"  NOT included, similar names: {left}"); self.left_out.append(left)
            self.suggested.append(hit["company"] or n)
        for o in resolve(list(owners)): add(self.owner(o, max_pages), o)
        unique = list({f.get("fdcId"): f for f in foods}.values())
        self.used = collections.Counter(f["recordSource"] for f in unique)
        return unique, searched

    def meta(self):
        names = {"local database": f"Local FDC database, USDA release {self.local.release}" if self.local else "", "live USDA": "USDA FoodData Central API, live (Branded Foods)"}
        m = {"Pulled from": "; ".join(f"{names[k]}: {n} SKUs" for k, n in self.used.items()) or "nothing found"}
        if self.suggested: m["Company spellings"] = "Suggested by the local database for " + ", ".join(self.suggested) + "; not confirmed"
        if self.left_out: m["Similar names not included"] = " | ".join(self.left_out)
        if self.problems: m["Not found"] = " | ".join(self.problems)
        return m


# ---------------------------------------------------------------- output
COLS = ["fdcId", "devStatus", "previous_fdcId", "match", "gtinUpc", "brandOwner", "brandName", "description", "displayBrand", "displayName", "brandBasis", "foodCategory", "publishedDate", "modifiedDate", "recordSource",
        "upf_as_written", "upf_with_carveouts", "upf_all_carveouts", "carve_category", "test_a", "test_b", "carve_only", "excluded",
        "reformulation_candidate", "fop", "fop_detail", "gluten", "gluten_note", "vegan", "vegan_note",
        "kosher", "kosher_note", "halal", "halal_note", "servingSize", "servingSizeUnit", "n_ingredients", "ingredients"]


def rows_for(foods):
    rows, seen = [], set()
    for f in foods:
        if f.get("fdcId") in seen: continue
        seen.add(f.get("fdcId"))
        c = classify(f.get("ingredients", ""), f.get("foodCategory", ""), f.get("description", ""), f)
        r = {k: f.get(k, "") for k in COLS if k in f or k in ("fdcId",)}
        r.update(c)
        r["description"] = (f.get("description") or "").strip()
        text, desc = (f.get("ingredients") or "").upper(), r["description"]
        if text.strip():
            r["gluten"], r["gluten_note"] = LS.gluten(text, desc)
            r["vegan"], r["vegan_note"] = LS.vegan(text)
            r["kosher"], r["kosher_note"] = LS.kosher(text, desc)
            r["halal"], r["halal_note"] = LS.halal(text, desc)
        r["fop"], r["fop_detail"] = LS.fop(f, nutrient)
        rows.append(r)
    return rows


def summary(rows):
    n = len(rows)
    ok = [r for r in rows if r.get("status") == "ok"]
    s = collections.OrderedDict()
    s["SKUs pulled"] = n
    s["SKUs with an ingredient list"] = len(ok)
    s["UPF, definition as written"] = sum(r["upf_as_written"] == "UPF" for r in ok)
    s["UPF, if natural flavourings/spice extracts are carved out"] = sum(r["upf_with_carveouts"] == "UPF" for r in ok)
    s["UPF, if all categories the departments asked about are carved out"] = sum(r["upf_all_carveouts"] == "UPF" for r in ok)
    s["Caught by test (a): colours / nonnutritive sweeteners"] = sum(bool(r["test_a"]) for r in ok)
    s["Reformulation candidates (only preservatives/gums/modified starch trigger it; indicative)"] = sum(r["reformulation_candidate"] == "yes" for r in ok)
    s["FOP: at least one 'High' (proposed Nutrition Info box)"] = sum(r.get("fop", "").startswith("High") for r in rows)
    s["FOP: not checked (no gram/ml serving or nutrients)"] = sum(r.get("fop") == "not checked" for r in rows)
    for k in ("gluten", "vegan", "kosher", "halal"):
        c = collections.Counter(r.get(k, "") for r in ok)
        s[f"{k.capitalize()}: no / check / eligible-or-labelled"] = f"{c['no']} / {c['check']} / {sum(v for kk, v in c.items() if kk.startswith(('eligible', 'labelled')))}"
    trig = collections.Counter()
    for r in ok:
        for part in filter(None, (r["test_a"] + "; " + r["test_b"] + "; " + r["carve_only"]).split("; ")):
            trig[part.split(":")[0]] += 1
    return s, trig


def write_xlsx(path, rows, meta, extra=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = "Summary"
    s, trig = summary(rows)
    hdr = Font(bold=True, color="FFFFFF"); fill = PatternFill("solid", fgColor="800020")
    ws.append(["Measure", "Value"]); [setattr(c, "font", hdr) or setattr(c, "fill", fill) for c in ws[1]]
    for k, v in s.items(): ws.append([k, v])
    ws.append([]); ws.append(["Trigger", "SKUs"]); [setattr(c, "font", Font(bold=True)) for c in ws[ws.max_row]]
    for k, v in trig.most_common(): ws.append([k, v])
    ws.append([]);
    for k, v in meta.items(): ws.append([k, v])
    ws.column_dimensions["A"].width = 70; ws.column_dimensions["B"].width = 40
    sk = wb.create_sheet("SKUs"); sk.append(COLS)
    for c in sk[1]: c.font = hdr; c.fill = fill
    for r in rows: sk.append([r.get(c, "") for c in COLS])
    for i, c in enumerate(COLS, 1):
        sk.column_dimensions[get_column_letter(i)].width = {"ingredients": 80, "description": 40, "test_b": 45}.get(c, 18)
    sk.freeze_panes = "A2"; sk.auto_filter.ref = sk.dimensions
    for name, (cols, data) in (extra or {}).items():
        x = wb.create_sheet(name); x.append(cols)
        for c in x[1]: c.font = hdr; c.fill = fill
        for d in data: x.append([d.get(c, "") for c in cols])
        for i, c in enumerate(cols, 1):
            x.column_dimensions[get_column_letter(i)].width = 50 if c in ("before", "after", "why", "previous_product", "dev_product") else 20
        x.freeze_panes = "A2"
    nt = wb.create_sheet("Read me")
    for line in __doc__.strip().splitlines(): nt.append([line])
    nt.column_dimensions["A"].width = 120
    wb.save(path)


def report(rows, meta, out, extra=None):
    s, trig = summary(rows)
    for k, v in s.items(): print(f"{k:<80} {v:>7}")
    print("Top triggers:", ", ".join(f"{k} ({v})" for k, v in trig.most_common(6)))
    if out:
        write_xlsx(out, rows, meta, extra); print("wrote", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["owners", "alias", "brand", "upc", "text", "template", "map", "local"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--sheet", help="map: sheet name (default: the sheet that looks most like a product list)")
    ap.add_argument("--set", action="append", default=[], help='map: correct a column, e.g. --set "Item #=sku_id" or --set "Notes="')
    ap.add_argument("--prev", action="append", default=[], help='local: force a match, e.g. --prev "P-102=1592622" or "P-104=new"')
    ap.add_argument("--match-fdc", action="store_true", help="local: find each product's previous version in FDC")
    ap.add_argument("--fdc-json", help="local: also save the converted list in FDC Branded Foods JSON layout")
    ap.add_argument("--owner", action="append", default=[], help="extra brand-owner spelling to include")
    ap.add_argument("--out"); ap.add_argument("--max-pages", type=int, default=60)
    ap.add_argument("--live", action="store_true", help="skip the local database and look everything up at USDA")
    ap.add_argument("--contact", help="add a Contact line with this text to the report's Summary sheet (default: none)")
    a = ap.parse_args()
    if a.cmd == "alias":
        if a.list or not a.args:
            for k, v in load_aliases().items(): print(f"{k}: " + " | ".join(v))
            return
        if len(a.args) < 2: sys.exit('usage: alias "Company" "Owner spelling 1" ["Owner spelling 2" ...]')
        print(f"saved {a.args[0]}: " + " | ".join(save_alias(a.args[0], a.args[1:]))); return
    if not a.args: sys.exit("missing argument")
    if a.cmd == "template":
        DEV.write_template(a.args[0]); print("wrote", a.args[0], "- fill in the 'Development SKUs' sheet"); return
    if a.cmd == "map":
        prop = MAP.propose_mapping(a.args[0], a.sheet)
        over = dict(x.split("=", 1) for x in a.set)
        m = dict(prop["mapping"]); m.update({k: v for k, v in over.items() if v}); [m.pop(k, None) for k, v in over.items() if not v]
        print(f"Sheet '{prop['sheet']}', headers on row {prop['header_row']}, {prop['rows']} product rows.")
        print(f"{'Their column':<30} {'-> template field':<20} {'confidence':<10} example")
        for h, f in m.items():
            c = "set by you" if h in over else f"{prop['confidence'].get(h, 0):.2f}"
            print(f"{h[:30]:<30} -> {f:<17} {c:<10} {(prop['samples'].get(h) or [''])[0][:50]}")
        if prop["unmapped"]: print("Not used:", ", ".join(h for h in prop["unmapped"] if h not in m))
        for n in prop["notes"]: print("note:", n)
        missing = [f for f in ("sku_id", "product_name", "ingredients") if f not in m.values()]
        if missing: print("MISSING required:", ", ".join(missing), '- add with --set "Their header=field"')
        if a.out:
            n = MAP.apply_mapping(a.args[0], prop, a.out, over); print(f"wrote {a.out} ({n} products) - review it, then run: local {a.out}")
        return
    if a.cmd == "local":
        recs, probs = DEV.read_dev_list(a.args[0])
        for p_ in probs: print("  check:", p_)
        print(f"  {len(recs)} development SKUs read from {a.args[0]} (your list stays on this computer"
              + ("; FDC is only queried for the company's published SKUs)" if a.match_fdc else "; no API call)"))
        if a.fdc_json:
            json.dump(DEV.to_fdc_json(recs), open(a.fdc_json, "w"), indent=1); print("wrote", a.fdc_json)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        meta = {"Source": f"Development list {os.path.basename(a.args[0])} (not FDC; screened locally)",
                "Screened at": stamp, "Tool": TOOL, "Definition": DEF_SOURCE, "Definition version": DEF_VERSION,
                "Input problems": len(probs),
                "Not checked": "'healthy' exclusion (21 CFR 101.65); whole-food exclusion needs judgement",
                "Status": "Screening aid only. Not a legal determination."}
        if a.contact: meta["Contact"] = a.contact
        rows = rows_for(recs)
        extra = None
        if a.match_fdc:
            look = Lookup(a.live)
            wanted = a.owner or sorted({r["brandOwner"] for r in recs if r["brandOwner"] not in ("", "Development")})
            if not wanted: sys.exit('--match-fdc needs --owner "Company" (a saved alias, company, brand or exact FDC brand-owner spelling)')
            cands, owners_ = look.names(wanted, a.max_pages)
            cand_rows = {r["fdcId"]: r for r in rows_for(cands)}
            changes, matches = [], []
            for rec, row in zip(recs, rows):
                if not rec.get("ingredients") and not rec.get("description"): continue
                top = REF.find_previous(rec, cands)
                forced = {k.strip().removeprefix("DEV:"): v.strip() for k, v in (x.split("=", 1) for x in a.prev)}
                sku = str(rec["fdcId"]).removeprefix("DEV:")
                if sku in forced:
                    if forced[sku].lower() == "new":
                        top = [dict(t, band="new product", confirm=False) for t in top] or []
                    else:
                        pick = [c for c in cands if str(c.get("fdcId")) == forced[sku]]
                        if pick:
                            top = [{"score": 1.0, "band": "set by you", "why": "chosen by you", "record": pick[0], "confirm": False}] + \
                                  [t for t in top if str(t["record"].get("fdcId")) != forced[sku]][:2]
                for i, mt in enumerate(top, 1):
                    c = mt["record"]
                    matches.append({"dev_sku": row["fdcId"], "dev_product": row["description"], "rank": i,
                                    "previous_fdcId": c.get("fdcId"), "previous_product": (c.get("description") or "").strip(),
                                    "gtinUpc": c.get("gtinUpc", ""), "published": c.get("publishedDate") or c.get("modifiedDate", ""),
                                    "score": mt["score"], "band": mt["band"] + (" - CONFIRM" if mt.get("confirm") else ""),
                                    "why": mt["why"]})
                best = top[0] if top else None
                if best and best["band"] != "new product":
                    row.update({"previous_fdcId": best["record"].get("fdcId"),
                                "match": f"{best['band']} {best['score']:.2f}" + (" - CONFIRM" if best["confirm"] else "")})
                    changes += REF.change_rows(row, cand_rows[best["record"].get("fdcId")], rec, best["record"], best)
                else:
                    row.update({"previous_fdcId": "", "match": "new product (no close match)"})
            n_ref = sum(1 for r in rows if r.get("previous_fdcId"))
            n_conf = sum(1 for r in rows if "CONFIRM" in (r.get("match") or ""))
            print(f"  previous version found for {n_ref} of {len(rows)} development SKUs; {n_conf} need confirming ('Matches' sheet)")
            for r in rows:
                if "CONFIRM" in (r.get("match") or ""): print(f"    confirm: {r['fdcId']} {r['description'][:45]} -> FDC {r['previous_fdcId']}")
            meta["Matched against"] = " | ".join(owners_)
            meta.update({{"Pulled from": "Compared with"}.get(k, k): v for k, v in look.meta().items()})
            extra = {"Reformulation changes": (["dev_sku", "dev_product", "previous_fdcId", "previous_product", "previous_published",
                                                "match", "change", "before", "after"], changes),
                     "Matches": (["dev_sku", "dev_product", "rank", "previous_fdcId", "previous_product", "gtinUpc",
                                  "published", "score", "band", "why"], matches)}
        report(rows, meta, a.out, extra); return
    if a.cmd == "text":
        print(json.dumps(classify(" ".join(a.args)), indent=1)); return
    look = Lookup(a.live)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if a.cmd == "owners":
        word = " ".join(a.args)
        c = look.local.owners(word) if look.local else None
        hit = look.local.find(word) if look.local else None
        if c or (hit and (hit["owners"] or hit["brands"] or hit["family"])):
            print(f"Local FDC database, USDA release {look.local.release}: {sum(c.values())} SKUs have '{word}' in the brand owner (exact counts):")
            for o, n in c.most_common(): print(f"  {n:>5}  {o}")
            if hit["owners"]:
                print(f"Suggested for {hit['company'] or word}, {sum(n for _, _, n in hit['owners'])} SKUs (check before saving):")
                for o, basis, n in hit["owners"]: print(f"  {n:>5}  {o}" + NOTE.get(basis, ""))
            if hit["brands"]:
                print(f"Brand names matching '{word}' (any company):")
                for b, n in hit["brands"]: print(f"  {n:>5}  {b}")
            for b, o, n in hit["family"]: print(f"  {n:>5}  {b} ({o})")
            for k, v in load_aliases().items():
                if word.lower() in k.lower(): print(f"  already saved as '{k}': " + " | ".join(v))
            return
        total, c = owners(look.fdc, word, min(a.max_pages, 5))
        print(f"{total} SKUs mention '{word}' in the brand owner. Spellings found:")
        for o, n in c.most_common(): print(f"  {n:>5}  {o}")
        if total and total > sum(c.values()):
            print(f"  (counts are from a sample of {sum(c.values())} of {total} SKUs; use 'brand' for exact totals)")
        saved = {k: v for k, v in load_aliases().items() if word.lower() in k.lower()}
        for k, v in saved.items(): print(f"  already saved as '{k}': " + " | ".join(v))
        return
    if a.cmd == "brand":
        foods, names = look.names(a.args, a.max_pages, a.owner)
        meta = {"Brand owners": " | ".join(names)}
    else:
        foods = []
        for u in a.args: foods += look.upc(u)
        meta = {"UPCs": " ".join(a.args)}
    meta.update({"Tool": TOOL, **look.meta(), "Pulled at": stamp,
                 "Definition": DEF_SOURCE, "Definition version": DEF_VERSION,
                 "Columns": "as written = definition text; with carve-outs = natural flavourings/spices exempt; all carve-outs = also the dairy, grain, legume, nut, oil, fresh-food and supplement categories the departments asked about",
                 "Not checked": "'healthy' exclusion (21 CFR 101.65); whole-food exclusion needs judgement",
                 "Status": "Screening aid only. Not a legal determination."})
    if a.contact: meta["Contact"] = a.contact
    print("Source:", meta["Pulled from"] + (". Add --live for the latest labels." if look.used["local database"] else ""))
    report(rows_for(foods), meta, a.out)


if __name__ == "__main__":
    main()
