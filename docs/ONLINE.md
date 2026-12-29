# Putting ReconcileX online

The website runs on Vercel. One PostgreSQL database holds all shops. Every record carries the number of its owner, so each owner sees only their own shop.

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

Make a free PostgreSQL database, in Singapore if possible. Copy its connection link. If it is in another region, change `sin1` in `vercel.json` to the nearest Vercel region, because a database far from the website makes every page slow. The link contains a password: never send it to a group chat.

## 2. Fill it, once, from one laptop

In PowerShell, in the project folder, one line at a time. The settings last only until this window is closed, so `.env` stays as it is.

```
$env:DATABASE_URL = Read-Host "Paste the database link"
$env:SHOPS_PASSWORD = Read-Host "Choose a password for the five owners, at least 10 characters"
$env:SECRET_KEY = "only-for-filling"
$env:DEMO_SHOP = "0"
.\.venv\Scripts\python.exe -m flask --app app shops
```

It first builds the shops on the laptop, then copies them. A shop that is already there is not changed, so it is safe to run again. Nothing is deleted.
Close this window afterwards, so that you do not work in the online database by mistake.

## 3. Start the website

Fill the database first (step 2). Then, on vercel.com, choose Add New > Project and import this repository. Vercel finds Flask and `app.py` by itself. `vercel.json` holds the region and the time limit.
Before pressing Deploy, add these under Environment Variables:

| Name | Value |
|---|---|
| `DATABASE_URL` | the database link |
| `SECRET_KEY` | the same long random text as in `.env` |
| `HTTPS` | `1` |
| `DEMO_SHOP` | `0`. Step 2 has already made the demo shop |
| `OCRSPACE_API_KEY`, `GEMINI_API_KEY`, `BREVO_API_KEY`, `BREVO_SENDER` | the same as in `.env` |
| `GOOGLE_SERVICE_ACCOUNT` | the whole text inside `google-key.json`, not its path |
| `ADMIN_PASSWORD` | at least 10 characters |
| `TASK_KEY` | a long random text. Put the same one in the GitHub secret `TASK_KEY` |

After the first deployment, set `SITE_URL` to the address of the website, such as `https://your-project.vercel.app`, and deploy again. Links in password emails use it.
For the daily alerts, also add `SITE_URL` in GitHub under Settings > Secrets and variables > Actions > Variables.

What is different on Vercel:
- Images are read only by OCR.space, because Tesseract cannot be installed there.
- One upload can be at most 4 MB in total.

The admin signs in on the usual page as `admin@reconcilex.example`. Its password is `ADMIN_PASSWORD`, at least 10 characters. Leave `ADMIN_EMAIL` empty.

## 4. Check it

- Sign in as two different owners, on a phone too.
- Read one image on the Payments page.
- Add your own shop, and ask for a new password with **Forgot your password?**
- Send a test email. Brevo may refuse it, because the internet address of Vercel can change. Then look at Authorised IPs in Brevo.

## Changing the data later

| What | How |
|---|---|
| Orders, payments, products, expenses | Sign in as that owner and use the website, so that stock, totals and history stay right |
| Look at the tables | The website of the database provider. Do not change amounts there |
| A copy of one shop | Settings > Download backup. It can be restored into a new, empty shop |
| A new column | Add it in `models.py` and `schema.sql`. The website adds it at the next start and keeps the old rows |
| The demo shop | `flask demo` |
