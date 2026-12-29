# Khata Kolom Corner

**DEMO ONLY.** Every name, phone number, address, transaction ID and amount in this folder is made up. The pictures are not real receipts.
One owner (Mahbub Alam), one business: stationery. All dates are around 26 December 2026.

## Open this shop

1. Start the website as usual and open http://127.0.0.1:5001.
2. Sign in with `owner@khata-kolom.example`. The password is in `README.md`, under **Shops to sign in to**. The first time takes about 10 seconds.

To go back to the first day, run `.\.venv\Scripts\python.exe -m flask --app app demo stationery` in the project folder. Only this shop is changed.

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
| `order-4-english-school-PASTE` or `order-4-english-school-UPLOAD` | Reads an order in English |
| `order-5-size-not-given-PASTE` | Shows "Spiral Notebook (size not clear)". You choose the right one |
| `order-6-product-we-do-not-sell-PASTE` | Shows that "Fountain Pen" is not in your inventory |
| `order-7-returned-before-PASTE` | Warns that this customer returned an order before |
| `order-8-bangla-new-address-PASTE` | A repeat customer with a new address. The old orders keep the old address |

### Folder 2: Payments, "A customer's proof"

These are the customer's screenshots. They wait until your own wallet message (folder 3) proves that the money arrived.

| File | What should happen |
|---|---|
| `proof-1-bkash-UPLOAD` | ৳250 is saved as not confirmed yet |
| `proof-2-nagad-UPLOAD` | ৳520 is saved as not confirmed yet |
| `proof-3-rocket-UPLOAD` | ৳480 is saved as not confirmed yet |
| `proof-4-edited-amount-UPLOAD` | Warning: it shows ৳1,400, but only ৳400 arrived |
| `proof-5-id-already-used-UPLOAD` | Warning: this transaction ID was already used |
| `proof-6-blurry-UPLOAD` | Some characters or the wallet name may be read wrongly. Correct them before saving |

### Folder 3: Payments, "My own wallet record"

These are the messages that you, the shop owner, get from the wallet.

| File | What should happen |
|---|---|
| `wallet-1-bkash-PASTE` | Confirms proof 1 and links it to ORD1162 |
| `wallet-2-nagad-PASTE` | Confirms proof 2 and links it to ORD1163 |
| `wallet-3-rocket-PASTE` | Confirms proof 3 and links it to ORD1164 |
| `wallet-4-three-together-PASTE` | Three messages at once. ORD1165 (proof 6) and ORD1166 are linked, and the first instalment of ORD1152 waits under Matching |
| `wallet-5-confirms-waiting-payment-PASTE` | Confirms a screenshot that was already waiting for ORD1157 |
| `wallet-6-bangla-PASTE` | A Bangla message for ORD1161 |
| `wallet-7-id-missing-PASTE` | Has no transaction ID, so it stays unconfirmed |

### Folder 4: Purchases

| File | What should happen |
|---|---|
| `receipt-1-restock-PASTE` or `receipt-1-restock-UPLOAD` | Three products. The lines add up to the printed total |
| `receipt-2-new-product-PASTE` or `receipt-2-new-product-UPLOAD` | One product is new. The site offers "New product" for that line |
| `receipt-3-photo-of-paper-PASTE` or `receipt-3-photo-of-paper-UPLOAD` | A tilted photo. If a number is misread, the site says that the lines do not match the total |

## Already in the shop

166 orders over six months, 28 customers (some buy often), 20 products and 3 suppliers. There are returns, cancelled orders,
low stock, instalments, discounts, a late payment, a late delivery, cash held by a courier, a refund to pay, bills to pay and a draft purchase.

## Extra records to add by hand

These are **not** in the database, so you can practise adding, editing and deleting.

**Customers.** A customer is made when you save an order, so type these in **Orders > New order**. You can edit a customer later, but not delete one.

| Name | Phone | Address |
|---|---|---|
| Ridwan Hossain | 01700002151 | Road 27, Dhanmondi, Dhaka |
| Bright Future Tutors | 01700002152 | Mirpur 10, Dhaka |
| Fariha Tasnim | 01700002153 | Khulshi, Chattogram |
| Emon Sarkar | 01700002154 | Sadar, Gazipur |
| Nowrin Akter | 01700002155 | Sector 4, Uttara, Dhaka |
| Dip Roy | 01700002156 | Zindabazar, Sylhet |

**Suppliers**

| Name | Phone |
|---|---|
| Motijheel Office Mart | 01700002951 |
| Chattogram Paper Mill | 01700002952 |
| Elephant Road Books | 01700002953 |

**Products**

| SKU | Name | Size or type | Cost | Price | Stock |
|---|---|---|---|---|---|
| PEN-FNT | Fountain Pen | Blue | 240 | 420 | 10 |
| NTB-DOT | Dotted Notebook | A5 | 130 | 230 | 15 |
| STP-PIN | Stapler Set |  | 95 | 170 | 12 |
| CLR-PCL | Colour Pencil | 24 shades | 160 | 280 | 15 |
| BAG-PCL | Pencil Pouch | Denim | 110 | 220 | 12 |
| RUL-30 | Steel Ruler | 30 cm | 28 | 55 | 30 |
| WHT-BRD | White Board | 2x3 feet | 640 | 980 | 4 |
| TAP-CLR | Clear Tape |  | 18 | 35 | 50 |

**Expenses**

| Category | Amount | Note |
|---|---|---|
| Packaging | 420 | Paper bags |
| Transport | 180 | Rickshaw to Nilkhet |
| Mobile bill | 300 | Shop number |
| Printing | 260 | Order slips |
