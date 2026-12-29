# Shapla Threads

**DEMO ONLY.** Every name, phone number, address, transaction ID and amount in this folder is made up. The pictures are not real receipts.
One owner (Farzana Islam), one business: clothing. All dates are around 26 December 2026.

## Open this shop

1. Start the website as usual and open http://127.0.0.1:5001.
2. Sign in with `owner@shapla-threads.example`. The password is in `README.md`, under **Shops to sign in to**. The first time takes about 10 seconds.

To go back to the first day, run `.\.venv\Scripts\python.exe -m flask --app app demo clothing` in the project folder. Only this shop is changed.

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
| `order-5-size-not-given-PASTE` | Shows "White Panjabi (size not clear)". You choose the right one |
| `order-6-product-we-do-not-sell-PASTE` | Shows that "Leather Belt" is not in your inventory |
| `order-7-returned-before-PASTE` | Warns that this customer returned an order before |
| `order-8-bangla-new-address-PASTE` | A repeat customer with a new address. The old orders keep the old address |

### Folder 2: Payments, "A customer's proof"

These are the customer's screenshots. They wait until your own wallet message (folder 3) proves that the money arrived.

| File | What should happen |
|---|---|
| `proof-1-bkash-UPLOAD` | ৳500 is saved as not confirmed yet |
| `proof-2-nagad-UPLOAD` | ৳1,560 is saved as not confirmed yet |
| `proof-3-rocket-UPLOAD` | ৳1,620 is saved as not confirmed yet |
| `proof-4-edited-amount-UPLOAD` | Warning: it shows ৳1,300, but only ৳300 arrived |
| `proof-5-id-already-used-UPLOAD` | Warning: this transaction ID was already used |
| `proof-6-blurry-UPLOAD` | Some characters or the wallet name may be read wrongly. Correct them before saving |

### Folder 3: Payments, "My own wallet record"

These are the messages that you, the shop owner, get from the wallet.

| File | What should happen |
|---|---|
| `wallet-1-bkash-PASTE` | Confirms proof 1 and links it to ORD1092 |
| `wallet-2-nagad-PASTE` | Confirms proof 2 and links it to ORD1093 |
| `wallet-3-rocket-PASTE` | Confirms proof 3 and links it to ORD1094 |
| `wallet-4-three-together-PASTE` | Three messages at once. ORD1095 (proof 6) and ORD1096 are linked, and the first instalment of ORD1082 waits under Matching |
| `wallet-5-confirms-waiting-payment-PASTE` | Confirms a screenshot that was already waiting for ORD1087 |
| `wallet-6-bangla-PASTE` | A Bangla message for ORD1091 |
| `wallet-7-id-missing-PASTE` | Has no transaction ID, so it stays unconfirmed |

### Folder 4: Purchases

| File | What should happen |
|---|---|
| `receipt-1-restock-PASTE` or `receipt-1-restock-UPLOAD` | Three products. The lines add up to the printed total |
| `receipt-2-new-product-PASTE` or `receipt-2-new-product-UPLOAD` | One product is new. The site offers "New product" for that line |
| `receipt-3-photo-of-paper-PASTE` or `receipt-3-photo-of-paper-UPLOAD` | A tilted photo. If a number is misread, the site says that the lines do not match the total |

## Already in the shop

96 orders over six months, 25 customers (some buy often), 20 products and 4 suppliers. There are returns, cancelled orders,
low stock, instalments, discounts, a late payment, a late delivery, cash held by a courier, a refund to pay, bills to pay and a draft purchase.

## Extra records to add by hand

These are **not** in the database, so you can practise adding, editing and deleting.

**Customers.** A customer is made when you save an order, so type these in **Orders > New order**. You can edit a customer later, but not delete one.

| Name | Phone | Address |
|---|---|---|
| Bushra Anjum | 01700001151 | House 21, Banani, Dhaka |
| Fahim Shahriar | 01700001152 | Nasirabad, Chattogram |
| Tasnia Farin | 01700001153 | Road 9, Dhanmondi, Dhaka |
| Golam Mostafa | 01700001154 | Sadar, Gazipur |
| Nabila Karim | 01700001155 | Mirpur 12, Dhaka |
| Oishi Dey | 01700001156 | Shibganj, Sylhet |

**Suppliers**

| Name | Phone |
|---|---|
| Narayanganj Knit | 01700001951 |
| Rajshahi Silk Point | 01700001952 |
| Islampur Fabrics | 01700001953 |

**Products**

| SKU | Name | Size or type | Cost | Price | Stock |
|---|---|---|---|---|---|
| KUR-GRN-M | Green Kurti | M | 500 | 920 | 8 |
| KUR-GRN-L | Green Kurti | L | 500 | 920 | 8 |
| KID-FRK-4 | Kids Frock | 4 years | 380 | 690 | 10 |
| KID-FRK-6 | Kids Frock | 6 years | 400 | 720 | 10 |
| HJB-BLK | Georgette Hijab | Black | 160 | 320 | 20 |
| PLZ-WHT | Palazzo | White | 290 | 550 | 12 |
| SAR-BEN | Benarasi Saree | Red | 7400 | 11900 | 2 |
| LNG-BLU | Check Lungi | Blue | 240 | 420 | 15 |

**Expenses**

| Category | Amount | Note |
|---|---|---|
| Packaging | 850 | Poly bags and tape |
| Transport | 300 | CNG to supplier |
| Photography | 1500 | Product photos |
| Mobile bill | 400 | Shop number |
