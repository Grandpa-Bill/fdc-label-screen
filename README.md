# FDC Label Screen: FDA ultra-processed food (UPF) analysis for branded foods

Screen any company's US food products against the **proposed FDA/USDA definition of ultra-processed food**,
from a built-in copy of USDA FoodData Central (Dec 17 FDC drop), with live USDA lookup for anything missing.

> *"Which of this company's SKUs would be ultra-processed under the proposed definition, and why?"*
> One command answers it, with the ingredient that triggered each result.

The same pull also screens the **proposed FDA front-of-package (FOP) Nutrition Info box**, and
**gluten-free, vegan, kosher and halal** eligibility.

**Commenting to FDA by January 4, 2027?** Jump to [Using this for your FDA comment](#using-this-for-your-fda-comment).
**No coding background?** Follow the [Quick start for regulatory teams](docs/QUICKSTART-regulatory.md) (Windows and Mac).

*Developed by Bill Broddy, founder of [Crush Dynamics](https://crushdynamics.com), Summerland, BC. Free and open source.*

## Why this exists

On December 2, 2026, HHS and USDA proposed the first federal research definition of ultra-processed food
(docket **FDA-2025-N-1793**; comments due January 4, 2027). It is based on the ingredient list, so it can be
tested product by product against the ~440,000 branded foods in FoodData Central (FDC).
This tool does that, quoting the definition exactly and showing its work.

Use it to:
- **Size the impact of the proposed UPF definition** on a company, brand, or category, with evidence for a docket comment.
- **Compare readings:** the definition as written, with the natural-flavourings carve-out, and with every category
  carve-out the departments asked about (yogurt, cheese, whole grains, legumes, nuts, oils, supplements, fresh food).
- **Find reformulation targets:** SKUs that fail only on preservatives, gums or modified starch
  (the `reformulation_candidate` column).
- **Check FOP exposure:** which SKUs would show "High" for saturated fat, sodium or added sugars.
- **Screen claims:** gluten-free, vegan, kosher and halal eligibility from the ingredient list.

## What it checks

| Screen | Basis | Answers |
|---|---|---|
| **Ultra-processed food (UPF)** | HHS/USDA proposed research definition, Dec 2 2026 (FDA-2025-N-1793). Exact text in [`references/`](references/upf-definition-2026-12-02.md) | UPF / not UPF, three readings, plus the triggering ingredient |
| **Front-of-package (FOP)** | FDA proposed Nutrition Info box, Jan 16 2025 (FDA-2024-N-2910). **Not final.** Low ≤ 5% DV, High ≥ 20% DV per serving | High: sodium / saturated fat / added sugars, or no High |
| **Gluten-free** | Gluten grains in the ingredients (21 CFR 101.91) | no / check / eligible (unverified) |
| **Vegan** | Animal-derived ingredients | no / check / eligible (unverified) |
| **Kosher** | Pork, shellfish, insects, meat with dairy; grape products need supervision | no / check / eligible (unverified) |
| **Halal** | Pork and alcohol; meat, gelatin and flavour sources | no / check / eligible (unverified) |

FDC holds **no certification data**. Gluten-free, vegan, kosher and halal are ingredient screens: they can rule a
product out or show nothing blocks it. They never certify. Each "no" or "check" names the ingredient responsible.

## Quick start

1. **Optional, for live lookups: get a free FDC API key:** https://fdc.nal.usda.gov/api-key-signup.html
   Save it in `~/.fdc_key`, or set the `FDC_API_KEY` environment variable. Never commit it.
2. **Install:** `pip install -r requirements.txt` (Python 3.9+)
3. **Run:**

```bash
# 1. Alias search: one company appears under many brand-owner spellings in FDC
python3 scripts/fdc_upf.py owners acme

# 2. Save the spellings that really are that company
python3 scripts/fdc_upf.py alias "Acme" "Acme Foods Inc." "ACME FOODS SAUCES DIVISION"

# 3. Pull every SKU and screen it
python3 scripts/fdc_upf.py brand "Acme" --out acme_screen.xlsx

# Or check specific products, or a single ingredient list
python3 scripts/fdc_upf.py upc 0012345678905 --out check.xlsx
python3 scripts/fdc_upf.py text "WATER, SUGAR, XANTHAN GUM, RED 40"
```

### The built-in product data

The skill ships with every branded food in USDA's [FoodData Central](https://fdc.nal.usda.gov/) as of its December 17, 2026 update
(434,125 products, 20 MB packed), so most lookups need no API key and no internet. The first lookup unpacks it to `~/.fdc`, which
takes about 15 seconds and 305 MB. Anything missing is looked up live. Add `--live` for current labels.

To use a newer or different database, put its path in `FDC_LOCAL_DB` or in a one-line file, `~/.fdc_local_db`. The tables it
needs are listed at the top of [`scripts/local_db.py`](scripts/local_db.py); [`tools/pack_db.py`](tools/pack_db.py) packs one to ship.

### Products still in development

Products not yet on the market aren't in FoodData Central. Most are reformulations of something that is, so the
tool can find the version already on shelf and show what your new formulation changes.

```bash
# 1. Read YOUR list as it is (.xls, .xlsx or .csv, any column names). The tool finds the header row and the right
#    sheet, proposes which column is which (with examples and confidence), and fills in its template.
python3 scripts/fdc_upf.py map "R&D pipeline.xls" --out dev_skus.xlsx
#    Fix any column it got wrong and rerun:  --set "Item #=sku_id"   or ignore one:  --set "Notes="

# 2. Screen the list and find each product's previous version in FDC
python3 scripts/fdc_upf.py local dev_skus.xlsx --match-fdc --owner "MyCo" --out dev_screen.xlsx
#    Matches marked CONFIRM are close calls. Settle them and rerun:  --prev "P-102=1592622"  or  --prev "P-104=new"
```

What you get, besides the usual screens:
- **Matches** sheet: the top three FDC candidates for each development product, with a score and the reason
  (same UPC; or product-name, ingredient and category similarity within your company's brand-owner spellings).
- **Reformulation changes** sheet: for each matched pair, ingredients added, removed and moved on the label, UPF
  triggers removed or added, and every screen before vs after (UPF, FOP, gluten-free, vegan, kosher, halal).

Your development list never leaves your computer. With `--match-fdc`, FDC is queried only for your company's
already-published products. The mapper catches grams vs mg, per-serving vs per-100 g columns, and "total sugars"
mistaken for "added sugars". Start from a blank template instead with `template dev_skus.xlsx`.

The Excel report has a **Summary** sheet (counts, top UPF triggers, definition version, pull date) and a
**SKUs** sheet with one row per product. See [`examples/example_output.csv`](examples/example_output.csv).
To add your own contact line to the Summary sheet, use `--contact "Name, email"`.

## Using this for your FDA comment

The proposed definition is open for comment on docket **FDA-2025-N-1793** until **January 4, 2027**:
https://www.regulations.gov/commenton/FDA-2025-N-1793-5129

**1. Run your portfolio.** Alias search your company, keep the spellings that are yours, pull with `--out`.

**2. Build an evidence table** from the Summary sheet:

| Measure | Your SKUs |
|---|---|
| SKUs screened | [from Summary] |
| UPF under the definition as written | [n] ([%]) |
| UPF if natural flavourings and spices are carved out | [n] ([%]) |
| UPF if all categories the departments asked about are carved out | [n] ([%]) |
| Caught only by prong (b) | [n] |
| Top three triggers | [e.g. added sweetener, natural flavour, preservative] |
| Reformulation candidates (fail only on preservatives, gums, modified starch) | [n] |

The gap between the three UPF rows shows how much each proposed carve-out matters to your products.
Example SKUs from the SKUs sheet (with the ingredient that triggered them) make the point concrete.

**3. Cite the method.** Suggested wording:

> Results were generated with FDC Label Screen v1.0.0 (github.com/Grandpa-Bill/fdc-label-screen), applying the
> HHS/USDA proposed research definition of ultra-processed food (December 2, 2026; definition version
> HHS-USDA-UPF-proposed-2026-12-02) to ingredient statements in USDA FoodData Central, pulled [date].

**4. State the limits** (they make the comment stronger, not weaker):
- Screening of ingredient statements as submitted to FDC, not a legal determination.
- The "healthy" exclusion (21 CFR 101.65) was not evaluated.
- Whole-food and fermentation exclusions need product-level judgement for borderline cases.

Every report carries the tool version, definition version and pull date, so your figures can be reproduced.

## Use it with Claude

This folder is also a Claude skill (`SKILL.md`).

- **Claude Code and other coding agents:** `npx skills add Grandpa-Bill/fdc-label-screen`
- **Claude app:** download
  [`fdc-label-screen.skill`](https://github.com/Grandpa-Bill/fdc-label-screen/releases/latest/download/fdc-label-screen.skill)
  from the latest release and add it as a skill. It is a zip of `SKILL.md`, `scripts/`, `data/` and `references/`.

Claude then runs
the alias search, **shows you the brand-owner spellings to choose from before pulling anything**, and reports
the results with their limits stated.

## How the UPF rules are applied

A processed food is UPF if it contains **(a)** a certified colour or a nonnutritive sweetener, or **(b)** a chemical
preservative or an added ingredient that imparts sweetness, flavour or texture. Prong (b) is waived for infant
formula and medical food, foods meeting FDA "healthy", whole foods (including fermented), and single-ingredient foods.

Three readings per SKU:
1. **As written:** the definition text only. Any added sweetener, including sugar, triggers (b).
2. **With carve-outs:** natural herbs, spices, extracts and flavourings don't trigger (b).
3. **All carve-outs:** also the dairy, grain, legume, nut, oil, fresh-food and supplement categories the
   departments asked about. These are comment questions, not the definition.

Tested on about 6,000 real FDC records. See [`CHANGELOG.md`](CHANGELOG.md) for what testing caught and fixed.

## Limits: read before citing results

- **Screening aid, not a legal determination.** Both the UPF definition and the FOP rule are proposals and may change.
- **FDC labels are as submitted by brand owners** and can be out of date. Check `publishedDate`.
- **Not evaluated:** the FDA "healthy" exclusion. The whole-food exclusion needs judgement on borderline products.
- **FOP:** many older labels have no added-sugars value; the report says how many.
- **Rate limits:** 1,000 FDC requests per hour per key, 200 products per request. Results are cached for 7 days.

## Certified ingredients

If you supply a certified ingredient (for example kosher or halal), list it in
[`data/certified_ingredients.json`](data/certified_ingredients.json). Products declaring it by that name won't be
flagged for that ingredient. The finished product still needs its own certification.

## Tests

`python -m pytest tests` runs hand-checked cases plus 30 real FDC records (public domain data).
If you think a product is misclassified, open an issue with its UPC, its ingredient list, and the answer you expect.

## Contact

- **Bill Broddy**, author, and founder of Crush Dynamics: bill@crushdynamics.com ·
  [LinkedIn](https://www.linkedin.com/in/williambroddy)
  Questions about the tool, using it for an FDA comment, or reformulating products it flags.
- **Bugs and misclassified products:** open a GitHub issue with the UPC, ingredient list and expected result.

## Credits and licence

By Bill Broddy ("Grandpa Bill"), founder of Crush Dynamics, Summerland, BC.
Data: USDA FoodData Central (public domain).
Code: [MIT](LICENSE). Docs and definition notes: [CC BY 4.0](LICENSE-docs).
The definition text in `references/` is a US government work.
