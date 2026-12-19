"""Pack a local FDC database into data/fdc_branded.pack, the copy that ships inside the skill.

    python tools/pack_db.py fdc_trimmed.db data/fdc_branded.pack

Each field is stored on its own and compressed (xz, in Python's standard library), with products sorted by company and
ingredient list so similar text sits together. scripts/local_db.py unpacks it on first use.
"""
import collections, json, lzma, os, pathlib, sqlite3, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import local_db as LDB

FILTERS = [{"id": lzma.FILTER_LZMA2, "preset": 9, "dict_size": 1 << 27}]


def number(v):
    if v is None: return ""
    t = repr(v); return t[:-2] if t.endswith(".0") else t


def pack(src, out):
    c = sqlite3.connect(pathlib.Path(src).resolve().as_uri() + "?mode=ro", uri=True)
    nutrients = collections.defaultdict(dict)
    for i, k, a in c.execute("select fdc_id, nutrient_key, amount from food_nutrients"): nutrients[i][k] = a
    text = [n for n, _ in LDB.PACK_COLUMNS]; tables = {r[0] for r in c.execute("select name from sqlite_master")}
    named = "product_names" in tables
    sql = ", ".join(("p." + n if named else "''") if n in LDB.NAME_COLUMNS else ("f." if n in ("description", "food_category") else "b.") + n for n in text)
    rows = c.execute(f"select {sql} from branded_food b join foods f on f.fdc_id = b.fdc_id" + (" left join product_names p on p.fdc_id = b.fdc_id" if named else "")).fetchall()
    at = {n: i for i, n in enumerate(text)}
    rows.sort(key=lambda r: (r[at["brand_owner"]] or "", r[at["ingredients"]] or "", r[at["description"]] or "", r[0]))
    raw = []
    for name, kind in LDB.PACK_COLUMNS:
        vals = [r[at[name]] for r in rows]
        if kind == "number": raw.append((name, kind, LDB.SEP.join(map(number, vals))))
        else:
            vals = [v or "" for v in vals]; assert not any(LDB.SEP in v or LDB.SPLIT in v for v in vals), name
            if kind == "repeated":
                code = {v: str(i) for i, (v, _) in enumerate(collections.Counter(vals).most_common())}
                raw.append((name, kind, LDB.SEP.join(code) + LDB.SPLIT + LDB.SEP.join(code[v] for v in vals)))
            else: raw.append((name, kind, LDB.SEP.join(vals)))
    for k in LDB.NUTRIENTS: raw.append((k, "number", LDB.SEP.join(number(nutrients[r[0]].get(k)) for r in rows)))
    names = c.execute("select brand_owner, company, basis from company_names where basis <> 'automatic' order by 2, 1").fetchall() if "company_names" in tables else []
    names = [list(x) for x in names]
    brands = [list(x) for x in c.execute("select brand_owner, brand_name, company from company_brands order by 1, 2")] if "company_brands" in tables else []
    meta = dict(c.execute("select key, value from db_meta")) if "db_meta" in tables else {}
    with ThreadPoolExecutor(4) as p: blobs = list(p.map(lambda x: lzma.compress(x[2].encode("utf-8"), filters=FILTERS), raw))
    head = {"release": meta.get("fdc_release_date", ""), "rows": len(rows), "columns": [[n, k, len(b)] for (n, k, _), b in zip(raw, blobs)],
            "companies": names, "brands": brands, "sha256": LDB.checksum(blobs, names, brands)}
    with open(out, "wb") as f:
        f.write(LDB.MAGIC + json.dumps(head, ensure_ascii=True).encode() + b"\n"); f.writelines(blobs)
    print(f"{out}: {len(rows)} products, {os.path.getsize(out) / 1048576:.1f} MB, USDA release {head['release']}")


if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    pack(*sys.argv[1:])
