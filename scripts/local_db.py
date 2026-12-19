"""Read branded foods from a local copy of FoodData Central, in the same shape the live API returns.

A packed copy of USDA's branded foods ships with the skill (data/fdc_branded.pack). It is unpacked once, on first use, into
~/.fdc (or the temporary folder if that can't be written). To use your own SQLite file instead, put its path in the
FDC_LOCAL_DB environment variable or in a one-line file, ~/.fdc_local_db. FDC_LOCAL_DB=off means live USDA lookups only.

Tables needed in your own file
  foods(fdc_id, description, food_category)
  branded_food(fdc_id, brand_owner, brand_name, gtin_upc, ingredients, serving_size, serving_size_unit, modified_date)
  food_nutrients(fdc_id, nutrient_key, amount)      amounts per 100 g or 100 ml; keys as in NUTRIENTS below
  db_meta(key, value)                               optional; fdc_release_date is shown on reports
  company_names(brand_owner, company, basis)        optional; suggests which spellings belong to a company
  product_names(fdc_id, brand, brand_basis, name)   optional; readable names shown beside USDA's own
  company_brands(brand_owner, brand_name, company)  optional; brands since sold, so filed under a former owner
The file is opened read-only.
"""
import collections, hashlib, json, lzma, os, pathlib, re, sqlite3, sys, tempfile, time, unicodedata

CONFIG = os.path.expanduser("~/.fdc_local_db")
NUTRIENTS = {"sodium_mg": (1093, "Sodium, Na", "MG"), "added_sugar_g": (1235, "Sugars, added", "G"),
             "saturated_fat_g": (1258, "Fatty acids, total saturated", "G"), "total_sugar_g": (2000, "Total Sugars", "G"),
             "fat_g": (1004, "Total lipid (fat)", "G"), "energy_kcal": (1008, "Energy", "KCAL"), "protein_g": (1003, "Protein", "G"),
             "carbs_g": (1005, "Carbohydrate, by difference", "G"), "fibre_g": (1079, "Fiber, total dietary", "G"),
             "calcium_mg": (1087, "Calcium, Ca", "MG")}
# ---- packed copy
PACK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "fdc_branded.pack")
MAGIC, SEP, SPLIT = b"FDCPACK1\n", "\x1f", "\x1e"
PACK_COLUMNS = [("fdc_id", "number"), ("gtin_upc", "text"), ("brand_owner", "repeated"), ("brand_name", "repeated"), ("description", "text"),
                ("food_category", "repeated"), ("ingredients", "text"), ("serving_size", "number"), ("serving_size_unit", "repeated"),
                ("modified_date", "repeated"), ("discontinued_date", "repeated"), ("market_country", "repeated"),
                ("brand", "repeated"), ("brand_basis", "repeated"), ("name", "text")]
NAME_COLUMNS = ("brand", "brand_basis", "name")
# Words that don't change which company is meant: "Target Stores" is Target.
GENERIC = set("THE INC INCORPORATED LLC L C LTD LIMITED CO COMPANY COMPANIES CORP CORPORATION LP LLP PLC HOLDINGS ENTERPRISES GROUP STORE STORES "
              "MARKET MARKETS SUPER SUPERMARKETS FOOD FOODS BRANDS BRAND FARM FARMS GROWERS PRODUCTS SALES INTERNATIONAL NORTH AMERICA USA US U S UNITED STATES OF".split())
NEEDED = {"foods": {"fdc_id", "description", "food_category"}, "food_nutrients": {"fdc_id", "nutrient_key", "amount"},
          "branded_food": {"fdc_id", "brand_owner", "brand_name", "gtin_upc", "ingredients", "serving_size", "serving_size_unit", "modified_date"}}
SELECT = """select b.fdc_id, b.gtin_upc, b.brand_owner, b.brand_name, f.description, f.food_category, b.ingredients,
            b.serving_size, b.serving_size_unit, b.modified_date from branded_food b join foods f on f.fdc_id = b.fdc_id where """


def _plain(s):
    """Capitals without accents, punctuation or a possessive: Nestlé -> NESTLE, McCormick's -> MCCORMICK."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"'S\b", "", s))


def _no_ending(s): return _plain(re.sub(r"\b(the|inc|incorporated|llc|ltd|limited|co|company|corp|corporation)\b", " ", s, flags=re.I))


def _words(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()
    w = re.sub(r"[^A-Z0-9]+", " ", re.sub(r"'S\b", "", s)).split()
    return w[1:] if len(w) > 1 and w[0] == "THE" else w


def _after(name, owner):
    """Words left in `owner` after it starts with `name` (["STORES"] for Target / Target Stores), or None."""
    joined = ""
    for i, w in enumerate(owner, 1):
        joined += w
        if joined == name: return owner[i:]
        if len(joined) >= len(name): return None
    return None


def digits(upc): return re.sub(r"\D", "", upc or "").lstrip("0")


def barcode_forms(upc):
    """The ways one barcode may be stored: USDA keeps leading zeros exactly as each company typed them."""
    d = digits(upc); return sorted({d, *(d.zfill(n) for n in (8, 10, 11, 12, 13, 14))}) if d else []


class LocalDB:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        tables = {r[0] for r in self.db.execute("select name from sqlite_master")}
        self.wide = "label_nutrients" in tables                # the packed copy keeps one row of nutrients per product
        for table, cols in NEEDED.items():
            if table == "food_nutrients" and self.wide: continue
            missing = cols - {r[1] for r in self.db.execute(f"pragma table_info({table})")}
            if missing: raise ValueError(f"{table} has no {', '.join(sorted(missing))}")
        meta = dict(self.db.execute("select key, value from db_meta")) if "db_meta" in tables else {}
        self.release = meta.get("fdc_release_date") or "date not recorded"
        self.has_companies, self.has_names = "company_names" in tables, "product_names" in tables
        self.moved = {(o, b): c for o, b, c in self.db.execute("select brand_owner, brand_name, company from company_brands")} if "company_brands" in tables else {}
        self._owners = self._brands = self._pairs = None

    def owner_counts(self):
        if self._owners is None:
            self._owners = dict(self.db.execute("select brand_owner, count(*) from branded_food where trim(brand_owner) <> '' group by 1"))
        return self._owners

    def owners(self, word):
        """Counter of every brand-owner spelling containing the word. Counts are exact."""
        w = _plain(word)
        return collections.Counter({o: n for o, n in self.owner_counts().items() if w and w in _plain(o)})

    def company(self, name):
        """(company, [(spelling, basis, SKUs)]) suggested for a company name, or (None, [])."""
        if not self.has_companies: return None, []
        rows = self.db.execute("select brand_owner, company, basis from company_names").fetchall()
        for same in (lambda c, b: b != "automatic" and _plain(c) == _plain(name),
                     lambda c, b: b == "automatic" and _no_ending(c) == _no_ending(name)):
            hit = [(o, c, b) for o, c, b in rows if same(c, b)]
            if hit and _plain(name):
                n = self.owner_counts()
                return hit[0][1], sorted(((o, b, n.get(o, 0)) for o, _, b in hit), key=lambda x: (-x[2], x[0]))
        return None, []

    def brand_counts(self):
        if self._brands is None:
            self._pairs = {(b, o): n for b, o, n in self.db.execute("select brand_name, brand_owner, count(*) from branded_food where trim(brand_name) <> '' group by 1, 2")}
            self._brands = collections.Counter()
            for (b, _), n in self._pairs.items(): self._brands[b] += n
        return self._brands

    def find(self, name):
        """What a company or brand name covers: owners [(spelling, basis, SKUs)], brands [(brand, SKUs)], family
        [(brand, owner, SKUs)]: longer brand names from a company that also uses this name ("Kellogg's Cheez It"), and
        similar [(name, SKUs)]: names left out because they may be someone else."""
        w = "".join(_words(name)); out = {"company": None, "owners": [], "brands": [], "family": [], "similar": [], "loose": False}
        if len(w) < 2: return out
        company, hits = self.company(name)
        rest = {o: r for o in self.owner_counts() if (r := _after(w, _words(o))) is not None}
        big = lambda d: sorted(d, key=lambda x: (-x[-1], x[0]))
        # a buyer may have no label records of its own, only brands it bought (Our Home: Pop Secret)
        buyer = next((c for c in sorted(set(self.moved.values())) if _plain(c) == _plain(name)), None)
        company = company or buyer
        if buyer or (hits and hits[0][1] != "automatic"):
            self.brand_counts(); out["company"] = company; gone, sold = collections.Counter(), collections.Counter()
            for (b, o), n in self._pairs.items():
                now = self.moved.get((o, b))
                if now == company: out["family"].append((b, o, n))
                elif now and o in {x for x, _, _ in hits}: gone[o] += n; sold[f"{b} (now owned by {now})"] += n
            out["owners"] = [(o, basis, n - gone[o]) for o, basis, n in hits]; out["similar"] = list(sold.items()); out["family"] = big(out["family"])
        else:
            own = {o: "same name" for o, _, _ in hits}
            for o, r in rest.items():
                if o not in own and set(r) <= GENERIC: own[o] = "similar name" if r else "same name"
            out["owners"] = big([(o, b, self.owner_counts()[o]) for o, b in own.items()])
            out["brands"] = big([(b, n) for b, n in self.brand_counts().items() if "".join(_words(b)) == w])
            exact = {b for b, _ in out["brands"]}; seq = f" {' '.join(_words(name))} "
            longer = {b for b in self.brand_counts() if b not in exact and seq in f" {' '.join(_words(b))} "}
            if not out["owners"] and not exact:                  # F. Whitlock & Sons for "Whitlock"
                out["brands"] = big([(b, self.brand_counts()[b]) for b in longer]); out["loose"] = True
            else:
                want = _words(name)
                def prefixed(b, o):                              # the company's own name in front: Kellogg's Pop-Tarts
                    front = _words(b)[:-len(want)]
                    return bool(front) and _words(b) == front + want and _words(o)[:len(front)] == front
                makers = set(own) | {o for b, o in self._pairs if b in exact}
                others = collections.Counter()
                for (b, o), n in self._pairs.items():
                    if b not in longer or o in own: continue
                    if o in makers or prefixed(b, o): out["family"].append((b, o, n))
                    else: others[f"{b} (brand of {o})"] += n
                out["family"] = big(out["family"]); out["similar"] = list(others.items())
        used = {o for o, _, _ in out["owners"]}
        out["similar"] = big(out["similar"] + [(o, self.owner_counts()[o]) for o in rest if o not in used])
        return out

    def by_brand(self, brand, owner=None):
        return self._records("b.brand_name = ?" + (" and b.brand_owner = ?" if owner is not None else ""), (brand,) if owner is None else (brand, owner))

    def by_company(self, owner, company=None):
        """Products under one exact spelling, leaving out brands the company has since sold."""
        return [f for f in self._records("b.brand_owner = ?", (owner,)) if not company or self.moved.get((owner, f["brandName"]), company) == company]

    def by_owner(self, owner):
        want = owner.strip().lower()
        return [r for o in self.owner_counts() if o.strip().lower() == want for r in self._records("b.brand_owner = ?", (o,))]

    def by_upc(self, upc):
        d, forms = digits(upc), barcode_forms(upc)
        if not d: return []
        found = self._records(f"b.gtin_upc in ({','.join('?' * len(forms))})", forms)
        # a few barcodes are stored with spaces or dashes
        return found or self._records("ltrim(replace(replace(b.gtin_upc, '-', ''), ' ', ''), '0') = ?", (d,))

    def _records(self, where, args):
        out = collections.OrderedDict()
        for i, upc, owner, brand, desc, cat, ing, size, unit, date in self.db.execute(SELECT + where, args):
            out[i] = {"fdcId": i, "gtinUpc": upc or "", "brandOwner": owner or "", "brandName": brand or "", "description": desc or "",
                      "foodCategory": cat or "", "ingredients": ing or "", "servingSize": size, "servingSizeUnit": unit or "",
                      "modifiedDate": date or "", "publishedDate": "", "recordSource": "local database", "foodNutrients": [],
                      "displayBrand": "", "displayName": "", "brandBasis": ""}
        ids = list(out)
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            if self.has_names:
                for i, b, basis, n in self.db.execute(f"select fdc_id, brand, brand_basis, name from product_names where fdc_id in ({','.join('?' * len(part))})", part):
                    out[i].update(displayBrand=b or "", displayName=n or "", brandBasis=basis or "")
            if self.wide:
                keys = list(NUTRIENTS)
                got = ((r[0], key, v) for r in self.db.execute(f"select fdc_id, {', '.join(keys)} from label_nutrients where fdc_id in ({','.join('?' * len(part))})", part)
                       for key, v in zip(keys, r[1:]))
            else: got = self.db.execute(f"select fdc_id, nutrient_key, amount from food_nutrients where fdc_id in ({','.join('?' * len(part))})", part)
            for i, key, amount in got:
                if key in NUTRIENTS and amount is not None:
                    nid, name, u = NUTRIENTS[key]
                    out[i]["foodNutrients"].append({"nutrientId": nid, "nutrientName": name, "unitName": u, "value": amount})
        return list(out.values())


def checksum(blobs, companies, brands):
    h = hashlib.sha256(json.dumps([companies, brands], ensure_ascii=True).encode())
    for b in blobs: h.update(b)
    return h.hexdigest()


def unpack(pack, dest):
    """Turn the packed copy into a SQLite file. Written under a temporary name, so a half-finished file is never used."""
    with open(pack, "rb") as f:
        if f.readline() != MAGIC: raise ValueError("not a packed FDC file")
        head = json.loads(f.readline()); blobs = [f.read(n) for _, _, n in head["columns"]]
    if checksum(blobs, head["companies"], head["brands"]) != head["sha256"]: raise ValueError("the packed file is damaged")
    col = {}
    for (name, kind, _), b in zip(head["columns"], blobs):
        t = lzma.decompress(b).decode("utf-8")
        if kind == "repeated":
            words, codes = t.split(SPLIT); words = words.split(SEP); v = [words[int(x)] for x in codes.split(SEP)]
        else:
            v = t.split(SEP)
            if kind == "number": v = [None if x == "" else int(x) if name == "fdc_id" else float(x) for x in v]
        if len(v) != head["rows"]: raise ValueError(f"the packed file is damaged ({name})")
        col[name] = v
    part = f"{dest}.{os.getpid()}.part"
    if os.path.exists(part): os.remove(part)
    db = sqlite3.connect(part, isolation_level=None)
    try:
        db.execute("pragma journal_mode=off"); db.execute("pragma synchronous=off"); db.execute("begin")
        def table(name, cols):
            db.execute(f"create table {name}({', '.join(c + (' integer primary key' if c == 'fdc_id' else '') for c in cols)})")
            db.executemany(f"insert into {name} values({','.join('?' * len(cols))})", zip(*(col[c] for c in cols)))
        table("foods", ["fdc_id", "description", "food_category"])
        table("branded_food", ["fdc_id"] + [n for n, _ in PACK_COLUMNS if n not in ("fdc_id", "description", "food_category", *NAME_COLUMNS)])
        table("product_names", ["fdc_id", *NAME_COLUMNS])
        table("label_nutrients", ["fdc_id", *NUTRIENTS])
        db.execute("create table company_names(brand_owner, company, basis)"); db.executemany("insert into company_names values(?,?,?)", head["companies"])
        db.execute("create table company_brands(brand_owner, brand_name, company)"); db.executemany("insert into company_brands values(?,?,?)", head["brands"])
        db.execute("create table db_meta(key, value)"); db.execute("insert into db_meta values('fdc_release_date', ?)", (head["release"],))
        for c in ("gtin_upc", "brand_owner", "brand_name"): db.execute(f"create index by_{c} on branded_food({c})")
        db.execute("commit")
    finally: db.close()
    try: os.replace(part, dest)
    except OSError:                       # another run finished first and is using it
        os.remove(part)
        if not os.path.exists(dest): raise


def built_in():
    """The copy that ships with the skill, unpacked on first use; None if this copy of the skill has no packed file."""
    if not os.path.isfile(PACK): return None
    with open(PACK, "rb") as f: f.readline(); head = json.loads(f.readline())
    name = f"fdc_branded_{head['release']}_{head['sha256'][:8]}.db"
    folders = [os.path.join(os.path.expanduser("~"), ".fdc"), os.path.join(tempfile.gettempdir(), "fdc")]
    for d in folders:
        if os.path.isfile(os.path.join(d, name)): return LocalDB(os.path.join(d, name))
    for d in folders:
        try:
            os.makedirs(d, exist_ok=True); t = time.time()
            print(f"Setting up the built-in FDC database, USDA release {head['release']} (first use only)...", file=sys.stderr, flush=True)
            unpack(PACK, os.path.join(d, name)); print(f"  ready in {time.time() - t:.0f} seconds", file=sys.stderr)
            return LocalDB(os.path.join(d, name))
        except (OSError, sqlite3.Error) as e: print(f"  can't write to {d}: {e}", file=sys.stderr)
    return None


def open_default():
    """Your own database if one is set, otherwise the built-in copy, otherwise None. A problem is always reported."""
    path = os.environ.get("FDC_LOCAL_DB", "").strip()
    if not path and os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8-sig") as f: path = f.readline().strip().strip('"')
    if path.lower() == "off": return None
    if path:
        path = os.path.expanduser(path)
        try:
            if not os.path.isfile(path): raise ValueError("file not found")
            return LocalDB(path)
        except (ValueError, sqlite3.Error) as e: print(f"Local FDC database can't be used ({path}: {e}).", file=sys.stderr)
    try: return built_in()
    except (ValueError, OSError, MemoryError, lzma.LZMAError, sqlite3.Error) as e:
        print(f"The built-in FDC database can't be used ({e}). Using live USDA lookups.", file=sys.stderr)
        return None
