# Quick start for regulatory teams

Screen your company's products against the proposed FDA/USDA ultra-processed food (UPF) definition in about
15 minutes. No coding knowledge needed: you copy and paste four commands.

You will need: a computer you can install software on, and your company's name as it appears on product labels.

---

## Step 1. Get a free FoodData Central key (2 minutes)

1. Go to https://fdc.nal.usda.gov/api-key-signup.html
2. Enter your name and email. The key arrives by email (a long string of letters and numbers).
3. Keep that email. Don't share the key or paste it into public documents.

## Step 2. Install Python (5 minutes, once)

**Windows**
1. Go to https://www.python.org/downloads/ and click the yellow **Download Python** button.
2. Run the installer. **Tick "Add python.exe to PATH"** at the bottom of the first screen, then click **Install Now**.

**Mac**
1. Go to https://www.python.org/downloads/ and download the macOS installer.
2. Open it and follow the prompts.

## Step 3. Download the tool (2 minutes)

1. Open https://github.com/Grandpa-Bill/fdc-label-screen
2. Click the green **Code** button, then **Download ZIP**.
3. Unzip it somewhere easy, e.g. your Documents folder. You'll have a folder called `fdc-label-screen-main`.

## Step 4. Open a command window in that folder

- **Windows:** open the `fdc-label-screen-main` folder in File Explorer, click in the address bar, type `cmd`, press Enter.
- **Mac:** right-click the folder in Finder, choose **New Terminal at Folder**.
  (If you don't see it: System Settings > Keyboard > Keyboard Shortcuts > Services, tick "New Terminal at Folder".)

## Step 5. Set up (copy and paste, once)

**Windows** (replace `YOUR_KEY` with the key from your email):
```
py -m pip install -r requirements.txt
setx FDC_API_KEY YOUR_KEY
```
Close the command window and open a new one in the same folder (Step 4), so it picks up the key.

**Mac:**
```
python3 -m pip install -r requirements.txt
echo YOUR_KEY > ~/.fdc_key
```

## Step 6. Run your screen

On Windows type `py`; on a Mac type `python3`. The examples use `py`.

**a. Find how your company is listed** (one company often appears under several names):
```
py scripts/fdc_upf.py owners "your company"
```
You'll see a list of names with product counts. Note the ones that are really your company
(ignore look-alikes such as unrelated firms or foreign subsidiaries you don't want).

**b. Save them under one short name:**
```
py scripts/fdc_upf.py alias "MyCo" "MyCo Foods Inc." "MYCO FOODS SAUCES DIVISION"
```

**c. Screen everything and save an Excel report:**
```
py scripts/fdc_upf.py brand "MyCo" --out MyCo_UPF_screen.xlsx
```
A company with a few thousand products takes a minute or two.

## Step 6b. Products still in development (optional)

Products not on the market yet aren't in FoodData Central. Use your existing R&D list (Excel or CSV) as it is.
Your list never leaves your computer.

**a. Let the tool read your list** (copy your file into the `fdc-label-screen-main` folder first):
```
py scripts/fdc_upf.py map "your list.xlsx" --out dev_skus.xlsx
```
It shows which of your columns it matched to which field, with an example from each. If one is wrong, rerun with
a correction, e.g. `--set "Item #=sku_id"`. Open `dev_skus.xlsx` to check it.

**b. Screen it, and find each product's current version on shelf:**
```
py scripts/fdc_upf.py local dev_skus.xlsx --match-fdc --owner "MyCo" --out dev_screen.xlsx
```
(`MyCo` is the short name you saved with the `alias` command in Step 6.) Open the **Reformulation changes** sheet to
see what each new formulation changes, e.g. "UPF triggers removed: chemical preservative".
If a match says **CONFIRM**, check the **Matches** sheet and tell the tool which is right:
`--prev "P-102=1592622"` (the FDC number), or `--prev "P-104=new"` if it is a new product.

## Step 7. Read the report

Open `MyCo_UPF_screen.xlsx`:
- **Summary** sheet: how many products are UPF under each reading, the top reasons, and the tool and
  definition versions to cite.
- **SKUs** sheet: one row per product. Filter `upf_as_written` to "UPF" and read `test_a` / `test_b`
  to see which ingredient triggered it.

For turning this into a docket comment, see "Using this for your FDA comment" in the
[README](../README.md#using-this-for-your-fda-comment). Comments are due **January 4, 2027**.

## If something goes wrong

| Message | What to do |
|---|---|
| `'py' is not recognized` / `command not found` | Python isn't installed or "Add to PATH" wasn't ticked. Reinstall (Step 2). |
| `No API key found; using DEMO_KEY` | The key wasn't saved. Repeat Step 5 and open a new command window. |
| `DEMO_KEY limit reached` | Same: your own key isn't being picked up. |
| `FDC rate limit reached` | You've used 1,000 requests this hour. Wait an hour; finished pages are cached. |
| 0 products found | Copy the company name exactly as shown by the `owners` command, including punctuation. |

## Questions

- Questions, help with an FDA comment, or reformulation: Bill Broddy, bill@crushdynamics.com
- Problems with the tool: open an issue at https://github.com/Grandpa-Bill/fdc-label-screen/issues

## Important

Results screen the ingredient statements companies submitted to FoodData Central. They are not a legal
determination, and the UPF definition is a proposal. Check any product you plan to cite against its current label.
