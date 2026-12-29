# Session log

For the whole group. Newest session first. Each entry says what changed, what was checked, and where to continue.

---

## 29 December 2026: one folder for each feature

The project does the same as before, but every feature now has its own folder, so each member can push their own part. There is no new package to install.

- The shared part is in `common/`. The features are in `module1/`, `module2/` and `module3/`. README.md has the map and the owners.
- The old `rules.py` is split: each feature has its own `rules.py`, and `common/rules.py` keeps the rules that several features need.
- The site also starts while some features are missing. The menu hides them, and Home shows which ones are ready.
- **Older entries below use the old places:** `features/f01_orders.py` is now `module1/f01_orders/pages.py`, and `core.py`, `models.py`, `extract.py`, `apis.py`, `demo.py` and `sample_shops.py` are in `common/`. Start a shop file with `python -m common.sample_shops clothing`.

**Question:** How does the site know which features are there?  
**Answer:** `load()` in `common/loader.py` goes through the list of 12 features. `is_on()` checks that the folder has a `pages.py`, and that every feature in its `NEEDS` is there too. Then `load()` imports `pages.py`, and that registers the pages.

**Question:** How can Orders show a profit when Profit is not merged yet?  
**Answer:** It asks with `use("f08_profit", "profit_figures", ...)`. `use()` gives the real rule when F08 is there, and otherwise a simple replacement.

---

## 29 December 2026: the shops are normal accounts

The made-up shops now open with an email and a password, like every other shop. The sign-in page has no shop buttons, and no page says that they are samples. There is no new package to install.

- **Sign in:** the emails and the password are in `README.md`, under **Shops to sign in to**. A shop is made at its first sign-in on a laptop, in about 10 seconds.
- Every laptop makes the same orders, payments and stock from `samples/<shop>/shop.json`. Databases are not in Git, so what you add stays on your laptop.
- **Start again:** `flask demo clothing` takes one shop back to its first day, after asking. It replaces the button in Settings. If it is stopped halfway, the old records stay.
- **Did you press a shop button earlier on 29 December?** Then that shop still has its old labels. Run `flask demo clothing` once (or `stationery`, `beauty`). It removes what you added to that shop.
- Images stay on the laptop unless you switch on **Read images online**.
- Online nothing is made by signing in. `flask shops` makes the shops there with another password.
- The pictures in `samples` keep their DEMO ONLY band, so that nobody can take them for real receipts.
- The older way, one database file for each shop, still works. Those files keep their old names.

Main files: `sample_shops.py`, `demo.py`, `features/auth.py`, `features/settings.py`, `templates/login.html`, `templates/settings.html`, `samples/`, `tests/test_app.py`.

**Question:** How is a shop made when its owner signs in for the first time?  
**Answer:** `login()` looks for the email in the database. If it is not there, `first_sign_in` in `sample_shops.py` checks that we are on a laptop, that the password is right and that the email belongs to one of the five shops. Then `fill` makes the shop from `shop.json`.

**Question:** Why are the database files not in Git?  
**Answer:** A database is one binary file. If two people change it, Git cannot merge them, and one person's records would be lost. It can also hold private data. So we share the code and `shop.json`, and each laptop makes the same shop from them.

**Question:** The sample shops are in the same database as my own shop. Why do the records not mix?  
**Answer:** Orders, payments, products and most other records have a `user_id`, and `q()` in `core.py` returns only the rows of the shop that is signed in. Order lines, installments and purchase lines have no `user_id`: they belong to a shop through their order or purchase.

**Question:** What is `MAKING` in `sample_shops.py`?  
**Answer:** A lock. If somebody presses **Sign in** twice, the second one waits until the shop is made and then opens it, so it is never made twice.

**Question:** What happens if the website stops while a sample shop is being reset?  
**Answer:** Nothing is lost. Deleting the old records and adding the new ones is one transaction with one `commit()`. If it does not finish, the database keeps the old records.

---

## 28 December 2026: money guide, safety, speed and six shops

Branch `rabita-profit`. There is no new package to install. The first start adds the column `profit_goal` to the user table.

### What was done

- **Money guide on Home:** safe to spend, the sales that cover your costs, the profit goal, what to buy again and stock that does not sell. Fixed rules in `rules.money_guide`, no AI.
- **Agreement:** images go to OCR.space only when the owner ticked the box at sign-up. New shops are no longer switched on by themselves. A shop can change it in Settings.
- **Safety:** forgotten password by email, sign-out after 2 hours without use, and browser rules that allow only this website's own scripts.
- **Speed:** orders are loaded once for each page (`rules.all_orders`).
- **Search** for customers, products and payments, and a backup reminder on Home.
- **Six shops:** `flask shops` puts them in one database. See `ONLINE.md`.

### What to know

- Everybody must sign in once again after this update.
- The browser rules (`Content-Security-Policy` in `core.py`) block scripts inside a page and files from other websites. A new feature must keep its script in `static/`.
- What is proven and what is not: `QUALITY.md`.

---

## 27 December 2026: one Home page

Commits `8b90593` and `8b714f7`, merged into `main`. No calculation, web address or database table was changed, and there is no new package to install.

### What was done

- **Home:** Dashboard became one Home page: cash and profit at the top, the five most urgent tasks, then the chart and payment checking. A new shop sees first steps instead of an empty chart.
- **Opens first:** sign-in and the demo button open Home. The menu went from 12 to 11 items. The full task list is still at `/today`, behind "See all".
- **Payment lines on Home** open exactly the payments they count.
- **Labels:** Cash says "now" or "all time". Reports says which orders it counts, and "December 2026" instead of "2026-12".
- **Wording:** "1 day late", not "1 days late", also in the alert emails.
- **Odd month:** typing December 9999 showed an error page. It now shows this month.
- **Password test:** opening Home after sign-in meant this test could no longer fail. It now checks the 8-try limit again. The limit itself always worked.

Main files: `features/f10_today.py`, `features/auth.py`, `features/f05_matching.py`, `core.py`, `templates/dashboard.html`, `templates/base.html`, `static/style.css`, `tests/test_app.py`.

### What was checked

- All 77 automatic tests pass on this laptop.
- In the browser, in the demo shop: Home, Cash, Reports and Matching at laptop and phone width.
- Not tried with a real account: the changed Google Sheets, Google Forms and email messages.

### What to know

- An expense saved as **Paid** with a future date lowers "Available cash now" straight away. Save future bills as **Bill due** until the group decides how this should work.

---

## 26 December 2026: three sample shops

Commit `31ecf47`, merged into `main`. Each laptop can now make its own made-up shop to practise with. All names, numbers and payments are invented and marked DEMO ONLY.

**Newer way:** since 29 December you sign in to these shops on the usual page, see above. The commands below still work.

| Laptop | Shop | Command, from the project folder |
|---|---|---|
| 1 | Shapla Threads (clothing) | `.\.venv\Scripts\python.exe sample_shops.py clothing` |
| 2 | Khata Kolom Corner (stationery) | `.\.venv\Scripts\python.exe sample_shops.py stationery` |
| 3 | Golap Glow (beauty) | `.\.venv\Scripts\python.exe sample_shops.py beauty` |

Stop any site already running on port 5001 first. The command prints the sign-in email, and the password is on the `PASSWORD` line in `sample_shops.py`.
Then follow `GUIDE.md` in your shop's folder under `samples`. There is no new package to install and no database file to send.

### What was done

- **Sample files:** 30 for each shop, in folders named after the page they belong to. PASTE means copy the text into the box. UPLOAD means choose the picture.
- **New fields:** delivery charge, discount and address on an order, expiry date on a product, and the owner's name in Settings.
- **Older databases:** missing columns are added when the site starts. Nothing is deleted.
- **Chat reader:** understands sizes, one-paragraph orders, common Bangla product names and numbers in words. Anything unclear is shown to the owner to choose.
- **Profit:** a free product with a delivery charge is no longer missing from "By product".

Main files: `sample_shops.py`, `samples/`, `extract.py`, `models.py`, `rules.py`, `core.py`, `features/f01_orders.py`, `tests/test_app.py`.

### What was checked

- All 72 automatic tests pass on this laptop.
- All 90 sample files were put through the real pages, on temporary copies of the shops.
- The reading of the older sample pictures did not get worse.

### What to know

- Two Bangla chat pictures (clothing and beauty) and one tilted receipt picture (stationery) are still partly misread. Their PASTE versions read correctly.
- The chat reader can still misread unusual messages. For example, "Red Kurti M 890" is read as 890 pieces. Always check the draft before saving.
- The samples are dated around 26 December 2026, so more items show as late as time passes.
- To start a shop again, stop the site, delete only that shop's file, such as `instance/shop_clothing.db`, and run the command again. **Never delete `reconcilex_v2.db`.** That is your own shop.

---

## 26 December 2026: known bugs fixed

The work was made on a separate branch and is now merged into `main`. Pull `main` to get it.

- **Change products** on an order now refuses a line with a quantity but no product, as New order does.
- The running total on New order shows straight away after a chat is read or saving is refused.
- Forms that reload after an error put back what was typed. Passwords and chosen files are never kept.
- With unsaved payments, a receipt or an order read from a chat on screen, the browser asks before leaving the page.
- **Change products** also refuses a total below the promised advance, as New order does.
- A refused payment keeps the date that was typed. Before, correcting only the amount saved it with today's date.
- `CLAUDE.md` is up to date.

Files: `features/f01_orders.py`, `features/f02_payments.py`, `static/app.js`, `templates/guest.html`, `templates/order_new.html`, `templates/payments.html`, `templates/purchases.html`,
`tests/test_app.py`, `CLAUDE.md`. There are now 44 automatic tests, all passing on this laptop.

**Question:** How does a form keep what was typed after an error?  
**Answer:** Before sending, `app.js` saves the typed values in the browser's `sessionStorage`. If the page comes back with a red error, it puts them back into the same form. They are removed as soon as the next page opens.

---

## 25–26 December 2026: website clean-up

### Summary

The site worked but felt like 12 separate features side by side. This session made it easier to use, made totals agree, and stopped forms from
losing unsaved work. No feature, web address or database table was removed or changed.

| | Start | End |
|---|---|---|
| Menu items | 17 | 12 |
| Automatic tests | 31 | 39, all passing on this laptop |
| Branch | `main` | made on a separate branch, now merged into `main` |

### How to see it on your laptop

First time? Follow **Set up a new laptop** in `README.md` instead.

1. Save or commit your own work first.
2. In a terminal inside the project folder:
   ```
   git switch main
   git pull
   ```
3. Start the site as described in `README.md`, open the demo shop, and press **Ctrl + F5** once.

No new package is needed. If a pull shows a conflict, stop and tell the group.
**Before you edit anything, pull `main` and make your own branch from it**, or your work may clash with these changes.

### What was done

| Commit | What changed for the shop owner | Main files |
|---|---|---|
| `c413335` | Related pages share tabs: Orders, Payments, Customers, Purchases. Icons are upright, not slanted. | `templates/ui.html`, `static/style.css`, nine page templates |
| `f4a67ef` | The menu went from 17 to 12 items, grouped as Selling, Stock, Money and Account. It fits a laptop screen without scrolling. | `templates/base.html`, `static/style.css` |
| `18546fc` | Long lists show "Showing 1–25 of 106", Previous, page numbers and Next, and keep the filter. Cards and buttons line up. | `templates/ui.html`, `templates/orders.html`, `static/style.css` |
| `b9a4116` | Page links are hidden while payments or a receipt are unsaved. A refused purchase keeps everything that was typed. | `features/f06_suppliers.py`, `templates/payments.html`, `templates/purchases.html`, `templates/base.html` |
| `34f855b` | Dashboard and Matching show the same totals. VAT and profit say what they cover. Problems come first on Matching. Tables become cards on phones. The database setting for Neon is in. | `features/f05_matching.py`, `features/f10_today.py`, `core.py`, `static/app.js`, `static/style.css`, five page templates |
| `2741791` | A refused order keeps everything that was typed. A line with a quantity but no product is refused, not silently left out. | `features/f01_orders.py`, `templates/order_new.html` |

`tests/test_app.py` changed in every commit. Features touched: F01, F02, F05, F06 and F10, plus labels or layout in most of the others.

### Problems found and fixed

- The Dashboard said 147 payments matched and Matching said 100. The Dashboard also counted courier cash. Both now use `match_rows` and say 100.
- After a refused purchase, **Read receipt** sent the receipt to the wrong address. The form now names its own address.
- A product from a customer's chat that is not in stock could be left out of the order without a message.
- Changing page after reading payments or a receipt threw the unsaved work away.
- White buttons lost their outline when pointed at or reached with the Tab key.
- An odd quantity such as `--5` could show an error page. It now shows a normal message.
- Browsers could keep an old `app.js` for a week after a change.

### What was checked

- All 39 tests pass on this laptop, using a temporary database.
- In the browser, in the demo shop: tabs, menu, page bar, totals, and the receipt, payment and order forms. No test record was saved.
- 20 pages at phone width: no table scrolls sideways.
- Brevo email: a real test email arrived.

---

## Viva questions and answers

Every member should be able to answer these and show the code.

### Pages and menu

**Question:** Did you remove features when you shortened the menu?  
**Answer:** No. All 12 features and their web addresses are still there. We grouped related pages under tabs so the owner finds them faster.

**Question:** What happens when I click the Matching tab?  
**Answer:** It is a normal link to `/reconcile`. Flask runs the same function as before, gets the data and returns the page. The tabs only changed how you get there.

**Question:** How does the menu know which item to highlight?  
**Answer:** Flask gives the name of the open page's function in `request.endpoint`. If it matches the item, or a name in the item's `also` list, the item gets the `on` class. See `templates/base.html`.

**Question:** Why show 25 records at a time?  
**Answer:** The database sends only 25 rows for each page, so the list loads quickly and stays easy to read as the shop grows.

**Question:** How do tables turn into cards on a phone?  
**Answer:** `app.js` copies each column's name onto its cells. In `style.css`, a rule for screens up to 767 pixels wide stacks the cells and shows that name beside each value. The HTML tables did not have to be rewritten.

**Question:** How do you know Home shows the right numbers?  
**Answer:** Home uses the same functions as the Cash, Reports and Matching pages, and a test compares them.

**Question:** Why show only five tasks on Home?  
**Answer:** The owner sees what matters first without scrolling. The full list is one click away. See `tasks[:5]` in `features/f10_today.py`.

**Question:** Why does Home's address still say `/dashboard`?  
**Answer:** Only the name on the page changed. Keeping the address means old links still work.

### Forms and saving

**Question:** Why did changing page lose the payments?  
**Answer:** They were not in the database yet, only on that page. A page link loads a new page, so they were gone. Now the links are hidden until the owner saves or discards.

**Question:** What does `rollback()` do?  
**Answer:** It cancels changes that were not committed. Without it, a new customer could be saved without their order.

**Question:** Why refuse an order with an incomplete line instead of skipping the line?  
**Answer:** If the site skipped it, the customer would get an incomplete order and the owner would not know.

**Question:** Why did Read receipt go to the wrong place after an error?  
**Answer:** A form with no `action` goes to the address that is open. After the error, that was the save address. Now the form names its own address.

### Numbers and database

**Question:** Why did two pages show different totals?  
**Answer:** They counted different things: one included courier cash. Now both use the same function, `match_rows`, so they cannot disagree.

**Question:** Why is VAT different on Expenses and Reports?  
**Answer:** Expenses shows VAT since the shop began. Reports shows only the chosen month or year. Each page now says which one it is. Both are estimates, not tax advice.

**Question:** What does `prepare_threshold: None` do in `core.py`?  
**Answer:** The database driver can remember repeated queries on one connection. Neon can share connections between requests, so a remembered query may be missing. `None` turns that remembering off. It is only used with an online database.

### Sample shops and new fields

**Question:** How does each laptop have a different database?  
**Answer:** The code is the same, but `DATABASE_URL` tells it which file to open. `sample_shops.py` sets that to a different file in `instance/` for each shop.

**Question:** Why does each sample shop have its own secret key?  
**Answer:** The key signs the login cookie. With different keys, a login from one shop is not accepted by another.

**Question:** What happens when the code has a new column but the database is older?  
**Answer:** `create_all()` only makes missing tables. `add_missing_columns()` in `core.py` compares each table with the code and adds the missing columns. It never deletes anything.

**Question:** How is an order's total worked out?  
**Answer:** Products, minus the discount, plus the delivery charge. It is the `total` property of `Order` in `models.py`. `check_discount` in `rules.py` refuses a discount bigger than the products cost.

**Question:** What happens if the chat reader is not sure about a size?  
**Answer:** It does not guess. `right_size` in `extract.py` returns `None`, the page shows "size not clear", and the owner chooses the product before saving.

**Question:** Why keep the address on the order when the customer already has one?  
**Answer:** The customer may move. Each order keeps the address it was sent to, so older orders stay correct.

### Testing and teamwork

**Question:** How do you know a test really works?  
**Answer:** We break the code on purpose in a copy. If the test does not fail, it is not checking anything.

**Question:** How do you know a change did not break something else?  
**Answer:** We run 77 automatic tests. Those that need a shop make it in a temporary database, so real data is never touched. We also check the page in the browser.

**Question:** Why use a branch?  
**Answer:** `main` stays safe while we work. We make and test the change on the branch, then merge it into `main` when it is ready.

**Question:** Did you use AI?  
**Answer:** Answer this honestly, in your own words. AI helped write and check code in this session, and the commit messages say so. Be ready to explain any line and change it live.

---

## Outstanding work and issues

### Decisions the group must make

- [ ] Ask the faculty: is this much AI-written code allowed? Is Render allowed? (Lab 6 uses Vercel.)
- [ ] Agree that this Flask version is the final one. An earlier version is on Vercel in another repository.
- [ ] Try the changes on `main` and tell the group about anything that looks wrong.
- [ ] Each member needs their own commits. Every commit in this repository so far is under one account.

### Known bugs and gaps

- [x] Fixed 26 December: **Change products** on an order left out a line with a quantity but no product, without a message (`order_edit` in `features/f01_orders.py`).
- [x] Fixed 26 December: the running total on New order stayed blank after an error until a product or quantity changed. The saved total was right.
- [x] Fixed 26 December: other forms, such as expenses and inventory, came back without the typed values when saving is refused.
- [x] Fixed 26 December: clicking a menu item or a tab cleared unsaved payments or an unsaved receipt without asking.
- [x] Fixed 26 December: `CLAUDE.md` was out of date.

### Not tested yet

- [ ] Google Forms import with a real form.
- [ ] Google Sheets export with a real sheet.
- [ ] Reading real screenshots. Similar characters get confused in transaction IDs (0/O, 1/I, 9/Y), so check before saving.
- [ ] The Neon setting with a real Neon database.
- [ ] The automatic tests on GitHub: they were green for `bf7cd86`. Check the **Actions** tab for the newest run.
- [ ] The third laptop is not set up.
- [ ] The sample shops on the other two laptops. They were only tried on this one.

### Before going online

- [ ] Bring in the remaining hosting changes from the deploy copy: `apis.py`, `Dockerfile`, `render.yaml` and `.gitignore`.
- [ ] Set the address and `TASK_KEY` that `.github/workflows/daily.yml` needs.
- [ ] Back up each shop from Settings before moving to one shared database.

### Improvements planned

1. Payment checking as the main strength: payment and order side by side, and "No clear match" below 50%.
2. A simple front page that shows what the product does.
3. Finishing touches: a lighter ৳ sign, more realistic demo data, and the API key under "Advanced".
4. Decide how a **Paid** expense with a future date should affect "Available cash now".
5. A read-only AI assistant is only an idea. It waits for the faculty's answer.

---

## Next session, in order

1. Check the **Actions** tab on GitHub: the tests should be green for `main`.
2. Send the two faculty questions, and agree on the final version as a group.
3. Everyone sets up their laptop, pulls `main`, signs in to one of the shops in `README.md` and follows its `GUIDE.md`.
4. Finish Google Forms: set the question titles, share the form with the service account as Editor, put its edit link in Settings, and import one made-up order.
5. Plan payment checking, agree on it, then build it in small steps.
6. Practise: each member explains one commit above and makes one small live edit.
7. After that: the front page, then going online.

**Resume here:** pull `main`, make your own branch, then start with task 1 above.
