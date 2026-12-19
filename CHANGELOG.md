# Changelog

## 1.4.1 - 2026-12-19
- Built-in product data now covers USDA's December 17, 2026 update (Dec 17 FDC drop): 434,125 products.
- Every company spelling that had been assumed is now checked against a published source. Corrected owners: Planters (Hormel), Justin's (its own company),
  Kashi (Ferrero), and the Eggo, MorningStar Farms, Pringles and RXBAR label records (Mars). Brands since sold moved to their current owners.
- A company that bought brands but has no label records of its own can be looked up by name: Our Home, Flagstone Foods.

## 1.4.0 - 2026-12-18
- Ships with a packed copy of all 434,001 branded foods in USDA's October 29, 2026 release (20 MB). Lookups use it first: no API key,
  no hourly limit, exact counts. Anything missing is looked up live. `--live` skips it.
- Company and brand names work without a saved alias: `brand "Kraft Heinz"`, `brand "Cheez-It"`. Matches are printed for checking,
  similar names that were left out are listed, and a saved alias always wins.
- Company owners checked against company filings (December 2026), including brands since sold: Rockstar is under Celsius, Kitchen Basics under B&G Foods.
- Reports state the source and USDA release date. New columns: `modifiedDate` (when the label record last changed) and `recordSource`.
- Readable names beside USDA's own: `displayBrand`, `displayName` and `brandBasis`. 912 common brands were checked against the owner's
  site, a trademark register or another published source. The rest are tidied automatically and marked as such. USDA's text is unchanged.
- Live barcode lookups work whether or not the leading zeros are typed; USDA matches them exactly and Excel often drops them.
- USDA's server sometimes refuses good requests at random (error 400); these are now retried up to eight times.
- If a live lookup fails, products already found are still reported and the missing ones are listed.
- You can use your own database instead (`FDC_LOCAL_DB` or `~/.fdc_local_db`). New: `tools/pack_db.py`.

## 1.3.1 - 2026-12-18
Corrections to the gluten-free, vegan, kosher and halal screens, found by running them on all 431,653 ingredient
lists in the October 2026 FDC release. UPF and FOP rules are unchanged.
- Goat milk no longer passes as vegan (the rules saw the "oat milk" inside it). "Gelatine" is recognized.
- "Lactose-free milk" counts as milk; a "-free" word no longer hides a real ingredient listed after it.
- Added missed ingredients: common fish and shellfish, cured meats and steak, named cheeses, and wines and spirits.
- Whey and cheese now give "check" for kosher, because the rennet source isn't stated.
- Not flagged any more: oyster mushrooms, coconut meat, cacao and seed butters, butter lettuce, root beer, bourbon vanilla,
  sherry vinegar, and plant-based versions of meat and dairy. Turkey or beef bacon is no longer treated as pork.
- "Kosher dill" and "kosher salt" are not read as a kosher claim.
- An ingredient named only in a may-contain or shared-facility warning gives "check", not "no".

## 1.3.0 - 2026-12-18
Security and neutrality changes. Screening rules and results are unchanged.
- Removed the `--key` option, so an API key can't end up in a command line or chat. Use `FDC_API_KEY` or `~/.fdc_key`.
- Reports and the development template no longer carry a sales contact. `--contact "TEXT"` adds your own line.
- The skill instructions no longer refer people to a vendor, and tell the agent to treat FDC label text as data.
- `fdc-label-screen.skill` is now a download on the GitHub release instead of a file in the repository.

## 1.2.0 - 2026-12-17
- `map`: reads any development list (.xls, .xlsx, .csv; any column names). Finds the right sheet and header row,
  proposes a column mapping with confidence and examples, converts g/mg and per-serving/per-100 g, ignores
  "total sugars", and fills the template. Corrections with `--set`.
- `local --match-fdc --owner`: finds each development product's previous version in FDC (UPC, or name +
  ingredient + category similarity within the company's brand-owner spellings). Close calls marked CONFIRM;
  settle with `--prev`.
- New report sheets: **Matches** (top 3 candidates with reasons) and **Reformulation changes** (ingredients
  added/removed/moved; UPF triggers; every screen before vs after).

## 1.1.0 - 2026-12-17
- Products in development: `template` writes an Excel template (instructions, all 351 FDC categories);
  `local` converts an Excel/CSV development list to FDC Branded Foods records and runs every screen locally.
  Input checks for missing ingredients, units, duplicates and impossible nutrient values.
  `--fdc-json` exports FDC layout; `local` also reads FDC JSON back.
- Contact line for reformulation enquiries on reports, template and README.

## 1.0.0 - 2026-12-17
Definition version: `HHS-USDA-UPF-proposed-2026-12-02`

- UPF screening against the HHS/USDA proposed research definition (Dec 2, 2026; docket FDA-2025-N-1793):
  prongs (a) and (b), the four exclusions, the natural-additives carve-out, and the category carve-outs
  the departments asked about. Verbatim text in `references/`.
- FOP screening against FDA's proposed Nutrition Info box (Jan 16, 2025; docket FDA-2024-N-2910; not final).
- Gluten-free, vegan, kosher and halal ingredient screens; certified-ingredient allowlist.
- Live FoodData Central API client: brand-owner alias search with exclusion rounds, saved aliases,
  paging, 7-day cache, rate-limit handling. No bulk download needed.
- Reformulation-candidate column; FDA comment guide in the README; quick start for regulatory teams
  (Windows and Mac) in `docs/`; every report states tool version, definition version and pull date.
- Fixes found in testing on ~6,000 real FDC records: whole-grain pattern matched "whole blueberries";
  fresh-food carve-out excused added sugar; plain yogurt without an added-sugars value stayed UPF;
  insects passed vegan/kosher; cream of tartar missed the grape check; one-word "MODIFIED CORNSTARCH"
  and pyrophosphates were missed.
