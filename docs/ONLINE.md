# Putting ReconcileX online

One Neon database holds all shops. Every record carries the number of its owner, so each owner sees only their own shop.
Ask the faculty first whether Render is allowed.

| Shop | Sign in as |
|---|---|
| Nokshi Corner | the **Open the demo shop** button |
| Shapla Threads, clothing | `owner@shapla-threads.example` |
| Khata Kolom Corner, stationery | `owner@khata-kolom.example` |
| Golap Glow, beauty | `owner@golap-glow.example` |
| Mayer Ranna, home-made food | `owner@mayer-ranna.example` |
| Charge Point, phone accessories | `owner@charge-point.example` |

Every person, number and amount in them is made up. The website does not say so for the five owners, because theirs are normal accounts.

## 1. Make the database

Make a free PostgreSQL project on neon.tech, in Singapore. Copy its connection link. The link contains a password: never send it to a group chat.

## 2. Fill it, once, from one laptop

In PowerShell, in the project folder, one line at a time. The settings last only until this window is closed, so `.env` stays as it is.

```
$env:DATABASE_URL = Read-Host "Paste the Neon link"
$env:SHOPS_PASSWORD = Read-Host "Choose a password for the five owners, at least 10 characters"
$env:SECRET_KEY = "only-for-filling"
$env:DEMO_SHOP = "0"
.\.venv\Scripts\python.exe -m flask --app app shops
```

It first builds the shops on the laptop, then copies them. A shop that is already there is not changed, so it is safe to run again. Nothing is deleted.
Close this window afterwards, so that you do not work in the online database by mistake.

## 3. Start the website

On render.com choose New > Blueprint and pick this repository. `render.yaml` lists the settings. Paste the Neon link in `DATABASE_URL`, and the OCR.space, Gemini and Brevo keys.
`SECRET_KEY` is made by Render. Links in password emails use the address of the website by themselves. With your own domain, set `SITE_URL`.

The admin signs in on the usual page as `admin@reconcilex.example`. Its password is `ADMIN_PASSWORD`, at least 10 characters. Leave `ADMIN_EMAIL` empty.

## 4. Check it

- Sign in as two different owners, on a phone too.
- Read one image on the Payments page.
- Add your own shop, and ask for a new password with **Forgot your password?**
- Add the internet address of Render under Authorised IPs in Brevo, if Brevo refuses the email.

## Changing the data later

| What | How |
|---|---|
| Orders, payments, products, expenses | Sign in as that owner and use the website, so that stock, totals and history stay right |
| Look at the tables | Neon > Tables, or the SQL Editor. Do not change amounts there |
| A copy of one shop | Settings > Download backup. It can be restored into a new, empty shop |
| A new column | Add it in `models.py` and `schema.sql`. The website adds it at the next start and keeps the old rows |
| The demo shop | `flask demo` |
