# ReconcileX

CSE471 group project: a finance assistant for small online sellers in Bangladesh. Only the shop owner signs in; customers never use it.
Flask, Jinja2, Bootstrap, SQLAlchemy. SQLite on a PC, PostgreSQL online. README.md has the file map.

## Working rules
- Say what you will do and get a yes before you install, delete, create or change anything, every time. Reading is fine without asking.
- Never delete the database in `instance/`, or replace `.env` with `.env.example`.
- Never open, print or copy the contents of `.env` or `google-key.json`. They hold live keys. Never commit them or `instance/`.
- Stay inside this folder. Do not touch other ReconcileX versions on this computer.
- Stay within the 12 features. Keep code simple: this is the group's first real software project.

## Three laptops
- The project must work the same on three Windows laptops: DESKTOP-58NI4T7, NABIHA-TAHSIN, and a third to be added later with nothing set up yet. The code moves between them through one private GitHub repo.
- At the start of a session, check for newer commits on GitHub and offer to pull before any edit. Before finishing, remind the owner to commit and push.
- If a pull conflicts, stop and explain. Never force-push or throw away uncommitted work.
- Never write one laptop's paths into the code. Paths that differ go in that laptop's `.env`.
- A new package goes in `requirements.txt`. After a pull that changes that file, offer to install it again.
- `.env`, `google-key.json` and `instance/` are not in Git. Each laptop needs its own copy, placed there by the owner.
- Shop data differs per laptop until all three use one online Neon database (same `DATABASE_URL` and `SECRET_KEY` in each `.env`). The `prepare_threshold` setting this needs is already in `common/core.py`, but untested with a real Neon database. Back up each shop from Settings before switching.

## Setting up a new laptop
Check each item first and skip what is already there. Ask before each install.
1. Git, and Python 3.12 or newer.
2. Tesseract from https://github.com/UB-Mannheim/tesseract/wiki with Bengali ticked under additional languages. `tesseract --list-langs` must show `ben` and `eng`.
3. In this folder: `python -m venv .venv`, then `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. Never copy `.venv` from another laptop.
4. Ask the owner to put `.env` and `google-key.json` here. In `.env`, `GOOGLE_SERVICE_ACCOUNT` must point to the key file and `TESSERACT_CMD` to this laptop's `tesseract.exe`. Ask the owner to check those two lines, without opening the file yourself.
5. Run the tests, start the site, and have the owner open the demo shop and read one sample image.
6. The owner adds this laptop's internet address under Authorised IPs in Brevo, then sends a test email. The address can change on another network.

## Course rules
- AI is allowed only for partial code and debugging. A student who can't explain or live-edit the code gets zero. So work in small steps and explain each change in plain words.
- The group needs a shared Git repo where each member makes their own commits. Never commit or push without being asked.
- No hardcoded data. Create, edit and delete must really work. Pages must work on phones.
- Not allowed: Django, core PHP, Firebase, Supabase, any CMS.
- Each member needs at least one external API.

## Commands (Windows PowerShell, from this folder)
- Start: `.\.venv\Scripts\python.exe -m flask --app app run --port 5001`, then open http://127.0.0.1:5001
- Test: `.\.venv\Scripts\python.exe -m pytest` (225 passed on 2026-12-29)
- Sample shops: five normal accounts, listed in `README.md` with their password. On a laptop each is made at its first sign-in. `flask demo clothing` resets one. The site must not say that they are samples.
- Check image reading: `.\.venv\Scripts\python.exe tests/ocr_check.py samples`

## Features
F01 orders and Google Forms import, F02 payment inbox, F03 inventory, F04 fulfilment, F05 payment matching, F06 suppliers,
F07 collections, F08 profit, F09 cash, F10 Today list and alerts, F11 expenses, F12 reports.
Each has its own folder in `module1/` (F01 to F03), `module2/` (F04 to F06) or `module3/` (F07 to F12), with its pages, rules, templates and tests. README.md has the map and the owners.
The shared part is in `common/`: image reading in `extract.py`, outside services in `apis.py`. `common/loader.py` switches on the features that are there, so the site also works while some are not merged.

## State on 2026-12-26
- Works on the first two laptops. The third is not set up. Not online yet.
- APIs: Google Forms and Sheets, OCR.space (used instead of Google Vision), Brevo email.
- Google Forms import is not proven. In the owner's shop, Settings > Google holds the service account email where the form's edit link should be. The form must also be shared with that email as Editor.
- Brevo refuses unknown internet addresses. A new PC's address must be added under Authorised IPs in Brevo.
- If OCR.space fails, the site quietly uses Tesseract. To test OCR.space itself, call `apis.cloud_ocr`.
- OCR confuses similar characters in transaction IDs (0/O, 1/I, 9/Y), so the owner must check before saving. Real screenshots are untested.

## Next: putting it online
- Plan: Render (Docker) for the site, Neon for PostgreSQL. Both need accounts, and so does GitHub.
- Two questions for the faculty first: is this much AI-written code allowed, and is Render allowed? Lab 6 uses Vercel.
- `ReconcileX-deploy.zip` has hosting fixes that the PC copies may lack, in `common/apis.py`, `Dockerfile`, `render.yaml` and `.gitignore` (the `common/core.py` part is done). Compare them before deploying, and don't replace `.env`, `google-key.json` or `instance/`.
