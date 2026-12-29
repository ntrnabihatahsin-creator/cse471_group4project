# ReconcileX

A finance assistant for small online sellers. Only the shop owner signs in. It keeps orders, customers, payments, stock,
suppliers and expenses together, and shows where every taka is. CSE471 project, 12 features.

## Keep the keys private

`.env` and `google-key.json` work like passwords, and `instance/` holds the shop data. Git ignores all three, so a copy from
GitHub does not have them. Never put them on GitHub, submit them, or send them to a group chat. If a key gets out, replace it.

## Set up a new laptop, once

1. Ask the owner of the repository to invite you on GitHub, and accept the invite.
2. Install Git and Python 3.12 or newer.
3. In PowerShell, run these one at a time, with your own name and GitHub email:

```
git clone https://github.com/ntrnabihatahsin-creator/cse471_group4project.git
cd cse471_group4project
git config user.name "Your GitHub username"
git config user.email "your GitHub email"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { copy .env.example .env }
.\.venv\Scripts\python.exe -m pytest
```

The `if` line makes your settings file only when there is none yet. Never copy over an existing `.env`: that would erase the keys.

The site works without keys. Only email, Google and online image reading stay off. If you need them, ask the owner for the keys privately.
On Mac or Linux, use `.venv/bin/python` and `cp` instead.

## Start the site

```
.\.venv\Scripts\python.exe -m flask --app app run --port 5001
```

Open http://127.0.0.1:5001 and press **Open the demo shop**, or sign in to one of the shops below. Shop data stays on each laptop, so you will not see anyone else's shop.
To read images, also install Tesseract with the Bangla language.
Messages can always be pasted as text without it.

| Command | What it does |
|---|---|
| `pytest` | runs the automatic tests on a temporary database. Tests that need a feature that is not merged yet are skipped |
| `pytest module1/f02_payments` | runs the tests of one feature |
| `flask demo` | makes the demo shop fresh again |
| `flask demo clothing` | takes one of the shops below back to its first day, after asking |
| `flask shops` | puts all six shops in one database, see [docs/ONLINE.md](docs/ONLINE.md) |
| `python tests/ocr_check.py samples` | measures how well the sample images are read |

Run these with `.\.venv\Scripts\python.exe -m` in front of `pytest` and `flask`, and `.\.venv\Scripts\python.exe` in place of `python`.

## Shops to sign in to

On a laptop, sign in on the usual page. The password of every shop is `DemoOnly-2026`.

| Email | Shop | Good for practising |
|---|---|---|
| `owner@shapla-threads.example` | Shapla Threads, clothing | many sizes, expensive sarees, returns |
| `owner@khata-kolom.example` | Khata Kolom Corner, stationery | many small orders |
| `owner@golap-glow.example` | Golap Glow, beauty | repeat buyers, expiry dates |
| `owner@mayer-ranna.example` | Mayer Ranna, home-made food | short expiry dates. It has no message files |
| `owner@charge-point.example` | Charge Point, phone accessories | an extra shop. It has no message files |

- All records in them are made up. The website itself does not say so, because these are normal accounts. If somebody asks, tell them.
- The website makes a shop the first time you sign in to it, in about 10 seconds. While it does, saving in another shop waits a few seconds.
- Every laptop starts with the same orders, payments and stock. What you add stays on your laptop, because databases are not in Git.
- The first three have a `GUIDE.md` in `samples/clothing`, `samples/stationery` and `samples/beauty`. The files are in folders named after the page they belong to, and each file name ends in PASTE or UPLOAD.
- The pictures of payments and receipts keep their DEMO ONLY band, so that nobody can take them for real receipts.
- Did you press a shop button on the sign-in page before? Then that shop still has its old labels. Run `flask demo clothing` once (or `stationery`, `beauty`).
- Online these shops get another password, see [docs/ONLINE.md](docs/ONLINE.md).

To open one of them in a database file of its own, stop the site and run `.\.venv\Scripts\python.exe -m common.sample_shops food`.

## Work in the group

Read [docs/SESSION_LOG.md](docs/SESSION_LOG.md) first: what changed, viva answers and what to do next.
Tell the group which files you will edit. Then get the newest `main` and make your own branch, named after you and your task:

```
git switch main
git pull
git switch -c yourname-task
```

## Where things are

| Folder or file | What it holds | Who |
|---|---|---|
| `app.py`, `common/` | the shared part: starts the site, database, sign-in, settings, page layout, Ask AI | everybody |
| `module1/f01_orders` | F01 Orders and customers | Priyota |
| `module1/f02_payments` | F02 Payment inbox, and Read with AI | Rabita |
| `module1/f03_inventory` | F03 Inventory | Aumity |
| `module2/f04_fulfilment` | F04 Fulfilment | Priyota |
| `module2/f05_matching` | F05 Payment matching | Rabita |
| `module2/f06_suppliers` | F06 Suppliers and purchases | Aumity |
| `module3/f07_collections` | F07 Collections and dues | Rabita |
| `module3/f08_profit` | F08 Profit and pricing | Rabita |
| `module3/f09_cash` | F09 Cash and courier | Priyota |
| `module3/f10_today` | F10 Home, Today list and alerts | Priyota |
| `module3/f11_expenses` | F11 Expenses and VAT | Aumity |
| `module3/f12_reports` | F12 Reports | Aumity |
| `tests/`, `conftest.py` | tests of the shared part and of the whole shop | everybody |
| `docs/`, `samples/`, `schema.sql` | session log, how to go online, made-up shops and images, the database for the report | everybody |

Inside a feature folder: `pages.py` holds the pages, `rules.py` the business rules, `templates/` the page designs and `test_*.py` the tests.
`__init__.py` names the features it needs. F06 has no `rules.py`: its rules are in `pages.py`.

In `common/`:

| File | What it holds |
|---|---|
| `loader.py` | switches on every feature that is in the project. A link to a missing one opens a "not added yet" page |
| `core.py` | database connection, login check, safe form reading, page filters |
| `models.py` | the 17 tables; totals and dues are calculated here |
| `rules.py` | the few rules that several features need |
| `extract.py` | text to fields, and image to text |
| `apis.py` | Google Forms, Google Sheets, OCR.space, Brevo, Gemini |
| `auth.py`, `settings.py`, `home.py`, `api.py`, `tasks.py`, `assistant.py` | shared pages: sign-in, settings, small pages, JSON API, daily work, Ask AI |
| `demo.py`, `sample_shops.py` | the demonstration shop and the five sample shops |
| `testing.py` | helpers for the tests |

## Automatic work

- A payment is matched by itself when one order is at least 90% likely and clearly ahead of the next.
- A customer's proof is checked against the owner's wallet record: confirmed, not confirmed, amount differs, ID already used.
- `.github/workflows/daily.yml` calls `/tasks/daily` every day: alerts, and once a month last month's report by email and to Google Sheets.

VAT and profit figures are estimates from the owner's own records, not tax advice.
Libraries stored in `common/static/`: Bootstrap (MIT), Bootstrap Icons (MIT), Inter and Noto Sans Bengali (SIL Open Font License).
