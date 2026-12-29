# Golap Glow

**DEMO ONLY.** Every name, phone number, address, transaction ID and amount in this folder is made up. The pictures are not real receipts.
One owner (Rubaiya Hasan), one business: beauty products. All dates are around 26 December 2026.

## Open this shop

1. Start the website as usual and open http://127.0.0.1:5001.
2. Sign in with `owner@golap-glow.example`. The password is in `README.md`, under **Shops to sign in to**. The first time takes about 10 seconds.

To go back to the first day, run `.\.venv\Scripts\python.exe -m flask --app app demo beauty` in the project folder. Only this shop is changed.

## Which file goes where

The **folder** name tells you the page. The **last word** of the file name tells you what to do:

- **PASTE** (`.txt`): open the file, copy everything, and paste it into the text box.
- **UPLOAD** (`.jpg`): choose the picture with the file button.

| Folder | Page in the menu | Choose this on the page | Button |
|---|---|---|---|
| `1-ORDERS-new-order` | Orders, then **New order** | nothing to choose | **Read order** |
| `2-PAYMENTS-customers-proof` | Payments | **A customer's proof** | **Read payments** |
| `3-PAYMENTS-my-own-wallet-record` | Payments | **My own wallet record** | **Read payments** |
| `4-PURCHASES-read-a-receipt` | Purchases | nothing to choose | **Read receipt** |

After reading, check the form and press its save button.
Some samples have both a PASTE and an UPLOAD file. They hold the same message, so use only one of them.
Go through the folders in order, from 1 to 4. A file that you use twice gives a different result, because the site remembers the first time.
Keep **Read images online** switched off in Settings. In a new shop it is already off.

### Folder 1: Orders, New order

| File | What should happen |
|---|---|
| `order-1-banglish-PASTE` or `order-1-banglish-UPLOAD` | Fills in the customer, the products and the advance |
| `order-2-banglish-one-paragraph-PASTE` | Finds both products, although everything is in one paragraph |
| `order-3-bangla-PASTE` or `order-3-bangla-UPLOAD` | Reads Bangla. The picture is harder than the text, so check the size, quantity and address |
| `order-4-english-PASTE` or `order-4-english-UPLOAD` | Reads an order in English |
| `order-5-shade-not-given-PASTE` | Shows "Matte Lipstick (size not clear)". You choose the right one |
| `order-6-product-we-do-not-sell-PASTE` | Shows that "Coffee Scrub" is not in your inventory |
| `order-7-returned-before-PASTE` | Warns that this customer returned an order before |
| `order-8-bangla-new-address-PASTE` | A repeat customer with a new address. The old orders keep the old address |

### Folder 2: Payments, "A customer's proof"

These are the customer's screenshots. They wait until your own wallet message (folder 3) proves that the money arrived.

| File | What should happen |
|---|---|
| `proof-1-bkash-UPLOAD` | ৳400 is saved as not confirmed yet |
| `proof-2-nagad-UPLOAD` | ৳850 is saved as not confirmed yet |
| `proof-3-rocket-UPLOAD` | ৳970 is saved as not confirmed yet |
| `proof-4-edited-amount-UPLOAD` | Warning: it shows ৳1,350, but only ৳350 arrived |
| `proof-5-id-already-used-UPLOAD` | Warning: this transaction ID was already used |
| `proof-6-blurry-UPLOAD` | Some characters or the wallet name may be read wrongly. Correct them before saving |

### Folder 3: Payments, "My own wallet record"

These are the messages that you, the shop owner, get from the wallet.

| File | What should happen |
|---|---|
| `wallet-1-bkash-PASTE` | Confirms proof 1 and links it to ORD1112 |
| `wallet-2-nagad-PASTE` | Confirms proof 2 and links it to ORD1113 |
| `wallet-3-rocket-PASTE` | Confirms proof 3 and links it to ORD1114 |
| `wallet-4-three-together-PASTE` | Three messages at once. ORD1115 (proof 6) and ORD1116 are linked, and the first instalment of ORD1102 waits under Matching |
| `wallet-5-confirms-waiting-payment-PASTE` | Confirms a screenshot that was already waiting for ORD1107 |
| `wallet-6-bangla-PASTE` | A Bangla message for ORD1111 |
| `wallet-7-id-missing-PASTE` | Has no transaction ID, so it stays unconfirmed |

### Folder 4: Purchases

| File | What should happen |
|---|---|
| `receipt-1-restock-PASTE` or `receipt-1-restock-UPLOAD` | Three products. The lines add up to the printed total |
| `receipt-2-new-product-PASTE` or `receipt-2-new-product-UPLOAD` | One product is new. The site offers "New product" for that line |
| `receipt-3-photo-of-paper-PASTE` or `receipt-3-photo-of-paper-UPLOAD` | A tilted photo. If a number is misread, the site says that the lines do not match the total |

## Already in the shop

116 orders over six months, 22 customers (some buy often), 20 products and 3 suppliers. There are returns, cancelled orders,
low stock, instalments, discounts, a late payment, a late delivery, cash held by a courier, a refund to pay, bills to pay and a draft purchase.

## Extra records to add by hand

These are **not** in the database, so you can practise adding, editing and deleting.

**Customers.** A customer is made when you save an order, so type these in **Orders > New order**. You can edit a customer later, but not delete one.

| Name | Phone | Address |
|---|---|---|
| Mehnaz Kabir | 01700003151 | House 9, Banani, Dhaka |
| Tanjila Akter | 01700003152 | Boyra, Khulna |
| Subarna Dey | 01700003153 | Amberkhana, Sylhet |
| Humayra Jahan | 01700003154 | Sector 3, Uttara, Dhaka |
| Lima Hossain | 01700003155 | Sadar, Gazipur |
| Nishat Anjum | 01700003156 | Road 15, Dhanmondi, Dhaka |

**Suppliers**

| Name | Phone |
|---|---|
| Sylhet Tea Tree Care | 01700003951 |
| Uttara Makeup Mart | 01700003952 |
| Khulna Organics | 01700003953 |

**Products**

| SKU | Name | Size or type | Cost | Price | Stock |
|---|---|---|---|---|---|
| SCR-COF | Coffee Scrub | 100g | 180 | 340 | 12 |
| TNR-GRN | Green Tea Toner | 120ml | 230 | 420 | 12 |
| FND-BGE | Liquid Foundation | Beige | 460 | 820 | 8 |
| MSC-BLK | Mascara | Black | 210 | 390 | 15 |
| LSN-ALM | Almond Lotion | 200ml | 240 | 430 | 12 |
| CMB-WOD | Neem Wood Comb |  | 70 | 160 | 20 |
| RMV-MKP | Makeup Remover | 150ml | 200 | 370 | 10 |
| PCK-MLT | Multani Mitti | 200g | 80 | 170 | 25 |

**Expenses**

| Category | Amount | Note |
|---|---|---|
| Packaging | 950 | Bubble wrap and boxes |
| Transport | 250 | CNG to Chawkbazar |
| Mobile bill | 400 | Shop number |
| Testers | 600 | Lipstick testers |
