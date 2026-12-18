# Changelog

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
