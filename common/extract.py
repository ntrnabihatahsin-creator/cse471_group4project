"""Reads payments, orders and receipts out of text, and text out of images.

Order of work:  image -> read_image() -> text -> parse_payment / parse_chat / parse_receipt -> draft
The owner always checks the draft before it is saved.
"""
import io
import os
import re
import unicodedata
from datetime import datetime
from functools import lru_cache

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
MONEY = r"([\d,]*\d(?:\.\d+)?|\.\d+)"
TAKA = r"(?:tk|bdt|taka|৳|টাকা)"


def clean(text):
    return (text or "").translate(BANGLA_DIGITS).replace("\u200c", "").replace("\u200d", "").replace("\r", "")


def number(text):
    try:
        return float(text.replace(",", ""))
    except (ValueError, AttributeError):
        return 0.0


def find_phone(text):
    """01712345678, +880 1712-345678 and 01712 345 678 all become 01712345678."""
    m = re.search(r"(?<!\d)(?:\+?88)?[ -]?(0[ -]?1(?:[ -]?\d){9})(?!\d)", text) or \
        re.search(r"\+?880[ -]?(1(?:[ -]?\d){9})(?!\d)", text)
    if not m:
        return ""
    digits = re.sub(r"\D", "", m.group(1))
    return digits if digits.startswith("0") else "0" + digits


def find_date(text):
    """Day comes before month, as in Bangladesh. Time is optional."""
    # "2:35 PM, 25 Dec 2026": some apps print the time first
    m = re.search(r"(\d{1,2}):(\d{2})\s*([ap]m)[ ,]+(\d{1,2}[ /-]\w+[ /-]\d{2,4})", text, re.I)
    if m and find_date(m.group(4)):
        return find_date(m.group(4)).replace(hour=int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0),
                                             minute=int(m.group(2)))
    time = r"(?:[\s,]+(?:at )?(\d{1,2}[:.]\d{2})(?:[:.]\d{2})?\s*([ap]m)?)?"
    shapes = [(r"(\d{4})-(\d{1,2})-(\d{1,2})" + time, "ymd"),
              (r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?!\d)" + time, "dmy"),
              (r"(\d{1,2})[ -]\s*([A-Za-z]{3})[a-z]*[\s,-]+(\d{4}|\d{2})(?!\d)" + time, "dmy")]
    for pattern, order in shapes:
        for m in re.finditer(pattern, text, re.I):
            a, b, c, clock, half = m.groups()
            year, month, day = (a, b, c) if order == "ymd" else (c, b, a)
            try:
                month = int(month) if month.isdigit() else datetime.strptime(month.title(), "%b").month
                year = int(year) + (2000 if len(year) == 2 else 0)
                hour, minute = map(int, re.split("[:.]", clock)) if clock else (0, 0)
                if half and half.lower() == "pm" and hour < 12:
                    hour += 12
                if hour > 23 or minute > 59:                 # a misread time must not lose the date
                    hour = minute = 0
                return datetime(year, month, int(day), hour, minute)
            except ValueError:
                continue
    return None


# ================================================================ payments (F02)
def find_txn_id(text):
    """The code after 'TrxID', 'TxnID', 'Transaction ID' or the Bangla label."""
    label = r"(?:tr[xn]?x?\s*\.?\s*[i1l]d|txn\s*\.?\s*[i1l]d|trans(?:action)?\s*\.?\s*(?:[i1l]d|no)|ট্রানজ[^\s:]*\s*আইডি)"
    for m in re.finditer(label + r"\s*[:.#\-]?\s*([A-Za-z0-9]{6,14})\b", text, re.I):
        # a real ID has a digit, but an image may show it as a letter (0 as O)
        if any(c.isdigit() for c in m.group(1)) or m.group(1).isupper() and len(m.group(1)) >= 8:
            return m.group(1).upper()
    if re.search(label, text, re.I):                         # label and value on different lines
        for word in re.findall(r"\b[A-Z0-9]{8,12}\b", text):
            if re.search(r"\d", word) and re.search(r"[A-Z]", word):
                return word
    return ""


def find_amount(text):
    """The first amount that is not a fee, charge or balance."""
    text = re.sub(r"(\d)\.(\d{3}\.\d\d)(?!\d)", r"\1,\2", text)            # 16.775.50 is a misread 16,775.50
    skip = r"(?:fee|charge|balance|ফি|চার্জ|ব্যালেন্স)\D{0,12}$"
    for pattern in (TAKA + r"\.?\s*" + MONEY, MONEY + r"\s*" + TAKA,
                    r"(?:amount|total|পরিমাণ)\D{0,8}" + MONEY):
        for m in re.finditer(pattern, text, re.I):
            if not re.search(skip, text[:m.start()], re.I) and number(m.group(1)) > 0:
                return number(m.group(1))
    return 0.0


def parse_payment(text):
    text = clean(text)
    low = text.lower()
    if "bkash" in low or "বিকাশ" in text:
        provider = "bKash"
    elif "nagad" in low or "নগদ" in text:
        provider = "Nagad"
    elif "rocket" in low or "রকেট" in text:
        provider = "Rocket"
    elif re.search(r"trx\s*id", low):                        # bKash SMS says TrxID, Nagad says TxnID
        provider = "bKash"
    elif re.search(r"txn\s*id", low):
        provider = "Rocket" if "from a/c" in low or find_txn_id(text).isdigit() else "Nagad"      # Rocket IDs are digits only
    else:
        provider = "Other"
    sender = re.search(r"(?:from|sender|প্রেরক|থেকে)\D{0,12}((?:\+?88)?0?1[\d -]{9,13})", text, re.I)
    others = re.sub(r"(?i)\b(?:to|receiver)\b(?:\s*a/?c)?\W{0,4}\+?\d[\d -]{9,15}|(?:প্রাপক)\W{0,4}\+?\d[\d -]{9,15}", "", text)   # "To" is the shop's own number
    return {"txn_id": find_txn_id(text), "amount": find_amount(text), "provider": provider,
            "sender": (find_phone(sender.group(1)) if sender else "") or find_phone(others),
            "paid_at": find_date(text), "text": text.strip()}


def who_sent(text):
    """'merchant' for a message about money received, 'buyer' for a customer's "Send Money" screen, '' when not sure."""
    if re.search(r"(?i)\breceived\b|\bcash in\b|পেয়েছেন|পেয়েছেন", text or ""):
        return "merchant"
    return "buyer" if re.search(r"(?i)send money|\bsent\b|successful|সেন্ড মানি|সফল", text or "") else ""


def split_messages(text):
    """Several SMS pasted together -> a list with one text for each."""
    start = (r"(?im)^(?=\s*(?:bkash|nagad|rocket|you have received|money received|cash in|payment received"
             r"|tk\.?\s*[\d,.]+ received|আপনি|বিকাশ|নগদ))")
    parts = [p.strip() for block in re.split(r"\n\s*\n", clean(text)) for p in re.split(start, block) if p.strip()]
    joined = []
    for part in parts:                                       # a title line belongs to the message under it
        if joined and not (find_amount(joined[-1]) and (find_txn_id(joined[-1]) or find_date(joined[-1]))):
            joined[-1] += "\n" + part
        else:
            joined.append(part)
    return joined


# ================================================================ customer chats (F01)
PLACES = (r"\b(?:road|rd|house|block|sector|flat|lane|avenue|thana|bazar|dhaka|mirpur|uttara|gulshan|banani|dhanmondi"
          r"|mohammadpur|badda|bashundhara|chattogram|chittagong|sylhet|khulna|rajshahi|barishal|gazipur|savar)\b"
          r"|রোড|বাসা|ঢাকা|মিরপুর")
UNITS = r"(?:x|pcs?|pieces?|ta|ti|টা|টি|পিস)"


def same_word(text):
    """For comparing names and codes: lower case, and 0/O and 1/I/L treated as equal."""
    return re.sub(r"[^a-z0-9\u0980-\u09ff]+", " ", (text or "").lower()).translate(str.maketrans("oil", "011")).strip()


# Common Bangla product words, so that "লাল কুর্তি" finds "Red Kurti". Add a word here when customers use a new one.
BANGLA_WORDS = {
    "লাল": "red", "নীল": "blue", "সবুজ": "green", "কালো": "black", "সাদা": "white", "হলুদ": "yellow", "গোলাপি": "pink", "মেরুন": "maroon",
    "কুর্তি": "kurti", "শাড়ি": "saree", "পাঞ্জাবি": "panjabi", "ওড়না": "orna", "স্কার্ফ": "scarf", "জামদানি": "jamdani", "সুতি": "cotton",
    "কটন": "cotton", "সিল্ক": "silk", "শাল": "shawl", "খাতা": "notebook", "নোটবুক": "notebook", "কলম": "pen", "পেন্সিল": "pencil",
    "মার্কার": "marker", "স্টিকি নোট": "sticky notes", "ডায়েরি": "diary", "জেল": "gel", "ফাইল": "file", "সাবান": "soap", "লিপস্টিক": "lipstick", "সিরাম": "serum",
    "ফেসওয়াশ": "face wash", "শ্যাম্পু": "shampoo", "নাইট": "night", "ক্রিম": "cream", "তেল": "oil", "কাজল": "kajal", "গোলাপ": "rose", "নিম": "neem",
    "অ্যালোভেরা": "aloe vera", "সানস্ক্রিন": "sunscreen"}
BANGLA_WORDS = {unicodedata.normalize("NFC", word): english for word, english in BANGLA_WORDS.items()}
BANGLA = "\u0980-\u09e5"                                     # Bangla letters, without the Bangla digits
# Whole words only, with common endings such as টা. Longer words go first, so "গোলাপি" (pink) is not read as "গোলাপ" (rose).
BANGLA_WORD = re.compile(rf"(?<![{BANGLA}])({'|'.join(sorted(BANGLA_WORDS, key=len, reverse=True))})(?:টা|টি|গুলো|এর|র)?(?![{BANGLA}])")
COLOURS = {"red", "blue", "green", "black", "white", "yellow", "pink", "maroon", "navy", "orange", "purple", "brown", "grey"}
SIZES = {"s", "m", "l", "xl", "xxl", "xxxl"}
WANTS = r"(?:nibo|nebo|lagbe|dorkar|den|dien|chai|নিব|নেব|লাগবে|দরকার|দিন|দেন|চাই|pathan|pathaben|please|পাঠান|পাঠাবেন)"
NUMBER_WORDS = {"দুই|দু|dui|du": 2, "তিন|tin": 3, "চার|char": 4, "পাঁচ|pach|panch": 5, "ছয়|choy": 6, "দশ|dosh": 10}
FILLER = re.compile(rf"(?<![\w{BANGLA}])(?:\d+\s*{UNITS}?|ta|ti|ache|available|apu|vai|vaiya|bhai|টা|টি|আছে|আপু|ভাই|ভাইয়া|{WANTS})(?![\w{BANGLA}])|[?!]", re.I)


@lru_cache(4096)
def in_english(text):
    """Bangla product words -> English. NFC: some keyboards type one letter as two signs."""
    return BANGLA_WORD.sub(lambda m: BANGLA_WORDS[m.group(1)], unicodedata.normalize("NFC", text or ""))


def plain(text):
    return same_word(in_english(text))


def words_of(text):
    """Lower-case words. The 'm in "I'm" is not size M."""
    return re.findall(rf"[a-z0-9{BANGLA}]+", re.sub(r"['’](?:m|s|d|ll|re|ve|t)\b", "", in_english(text).lower()))


def spelled(name):
    """A pattern that finds this name however it is spaced: "100ml" also finds "100 ml"."""
    parts = re.findall(rf"\d+|[a-z]+|[{BANGLA}]+", in_english(name).lower())
    return r"(?<![a-z0-9'’])" + rf"[^a-z0-9{BANGLA}]*".join(parts) + r"(?![a-z0-9])" if parts else r"(?!)"


def right_size(text, choices):
    """The same product in several sizes: take the one the text names. Unsure means None, so the owner chooses."""
    words, low = words_of(text), in_english(text).lower()

    def is_named(p):
        wanted = words_of(p.variant)
        return wanted and (all(w in words for w in wanted) or re.search(spelled(p.variant), low))
    named = [p for p in choices if is_named(p)]
    named = [p for p in named if not any(set(words_of(p.variant)) < set(words_of(other.variant)) for other in named)]   # Blue in Navy Blue
    if len(named) == 1:
        return named[0]
    only = choices[0]
    if named or len(choices) > 1:
        return None                                          # two sizes named, or none
    if only.variant:                                         # we have one size, and the text names another
        other = set(words) & (SIZES | COLOURS | {"size"}) - set(words_of(only.label))
        if only.variant.isdigit():
            other |= set(re.findall(rf"(?<!\d)\d{{{len(only.variant)}}}(?!\d|\s*{UNITS})", low))
        if other:
            return None
    return only


def only_name(text):
    """ "kurti 2 ta lagbe" -> "kurti" """
    return re.sub(r"\s+", " ", FILLER.sub(" ", in_english(text))).strip(" .,-")


def all_sizes(name, products):
    """Every size of the product that the text names. The longest product name wins.
    A short text such as "kurti" can fit several products: then all of them are returned."""
    wanted = plain(name)
    hits = [p for p in products if plain(p.label) in wanted or plain(p.name) in wanted]
    if hits:
        longest = max(hits, key=lambda p: len(p.name)).name
        return [p for p in hits if p.name == longest]
    wanted = plain(only_name(name))
    return [p for p in products if len(wanted) > 3 and wanted in plain(p.label)]


def find_product(name, products):
    """Match by SKU, then by the full name, then by name and size."""
    wanted, words = plain(name), words_of(name)
    if not wanted:
        return None
    for p in products:
        if same_word(p.sku) == wanted or f" {same_word(p.sku)} " in f" {wanted} ":
            return p
    choices = all_sizes(name, products)
    exact = [p for p in choices if words_of(p.label) == words]
    if exact:
        return exact[0]
    return right_size(name, choices) if len({p.name for p in choices}) == 1 else None


def find_count(text, product=None):
    """How many pieces, or None."""
    text = re.sub(r"^\s*\d{1,2}[.)]\s*(?=[^\W\d])", "", in_english(text).lower())     # "2) Blue Kurti" is a list number
    clear = re.search(r"^\W*(\d{1,3})\s*x\s", text) or re.search(r"(?<![a-z0-9])(\d{1,3})\s*(?:ta|ti|টা|টি)(?![a-z])", text)
    if clear:
        return max(int(clear.group(1)), 1)
    for part in (product.name, product.variant) if product else ():   # the 42 in "Panjabi 42" is a size
        text = re.sub(spelled(part), " ", text, count=1)
    price = r"(?!\d|\s*(?:tk|taka|টাকা|/-))"
    for pattern in (r"(?<![a-z0-9])(\d{1,3})\s*" + UNITS + r"(?![a-z])", r"(?:x|\*)\s*(\d{1,3})" + price, r"(?<![a-z0-9])(\d{1,3})" + price):
        m = re.search(pattern, text)
        if m:
            return max(int(m.group(1)), 1)
    return None


def find_address(line, has_product):
    """The part of a line that is an address: after its label, or the sentences that name a place."""
    line = re.sub(r"(?:\+?88)?01[\d -]{9,11}", "", line)
    if has_product:                                          # everything in one paragraph
        parts = re.split(r"(?<=[.?!।])\s+", line)
        places = [n for n, part in enumerate(parts) if re.search(PLACES, part, re.I)]
        line = " ".join(parts[places[0]:places[-1] + 1])
    m = re.search(r"(?:\b(?:address|addr|thikana|basha(?!\W*\d))\b|ঠিকানা)\W*(.+)", line, re.I)
    if m and not re.search(PLACES, line[:m.start()], re.I):
        line = m.group(1)
    return line.strip(" ,.")


SPLIT = re.compile(r"[,;+&?!।]|\.\s| (?:and|ar|sathe|with|আর|এবং|সাথে) ", re.I)
SKIP = re.compile(rf"^\W*(?:name|nam|নাম|address|addr|thikana|ঠিকানা|advance|অগ্রিম|phone|mobile|date|time)(?![\w{BANGLA}])|01\d{{9}}", re.I)
ONLY_COUNT = re.compile(r"^\W*\d{1,3}\s*" + UNITS + r"\s*(?:$|" + WANTS + ")", re.I)
LISTED = re.compile(r"^\s*\d{1,3}\s*" + UNITS + r"?\s+[A-Za-z\u0980-\u09ff]|^.+\s(?:x|\*)\s*\d{1,3}\s*$", re.I)


def split_line(line, products):
    """One line -> one piece for each product. A name such as "Shampoo & Conditioner" stays in one piece."""
    line = in_english(line)
    for p in products:
        if SPLIT.search(p.name):
            line = re.sub(spelled(p.name), lambda m: re.sub(r"[\s.,;+&?!]+", "\u00a0", m.group()), line, flags=re.I)
    return SPLIT.split(line)


def read_items(text, products):
    """The products in a chat. A size or product that is not clear stays in the list without a product, so the owner sees it."""
    rows, last = [], None                                    # last: what "2 ta nibo" is about

    def add(name, count, product=None, about=""):
        row = {"name": name, "count": count, "product_id": product.id if product else None, "about": about}
        rows.append(row)
        return row

    for line in text.splitlines():
        line = line.strip(" -•*\t")
        if not line or re.search(r"\d{1,2}[:.]\d{2}\s*[ap]m", line, re.I):   # the time above a message
            continue
        for piece in split_line(line, products):
            listed = LISTED.search(piece)
            if SKIP.search(piece) or re.search(PLACES, piece, re.I) and not listed:
                continue
            found = find_product(piece, products)
            colours = set(words_of(piece)) & COLOURS
            if not found and last and last["about"] and len({p.name for p in all_sizes(piece, products)}) != 1 and (colours or set(words_of(piece)) & SIZES) \
                    and not (colours and set(words_of(last["about"])) & COLOURS):
                found = find_product(f"{last['about']} {piece}", products)       # "Red Kurti M 2 ta, L 1 ta"
            choices, count = [] if found else all_sizes(piece, products), find_count(piece, found)
            if found:
                same = [r for r in rows if r["product_id"] == found.id]
                vague = [r for r in rows if r["about"] == found.name and not r["product_id"] and not (r["count"] and count)]
                if same:
                    last = same[0]
                    last["count"] = last["count"] or count
                elif vague:                                  # the size came later: "Red Kurti ache? Red Kurti M 2 ta"
                    last = vague[0]
                    last.update(name=found.label, product_id=found.id, count=last["count"] or count)
                else:
                    last = add(found.label, count, found, found.name)
            elif choices:                                    # we sell it, but the size is not clear
                about = choices[0].name if len({p.name for p in choices}) == 1 else ""
                name, sizes = about or only_name(piece), [w.upper() for w in words_of(piece) if w in SIZES]
                if sizes:                                    # a size that we do not have is a line of its own
                    name, about = f"{name} {' '.join(sizes)}", ""
                earlier = [r for r in rows if about and r["about"] == about and not (r["count"] and count)]
                if earlier:
                    last = earlier[-1]
                    last["count"] = last["count"] or count
                else:
                    last = add(f"{name} (size not clear)", count, about=about)
            elif ONLY_COUNT.search(piece):                   # "Red Kurti ache? 2 ta nibo": the number comes later
                if last:
                    if last not in rows:
                        rows.append(last)
                    last["count"] = last["count"] or count
            elif listed and "?" not in line:
                name = re.sub(r"^\s*\d+\s*" + UNITS + r"?\s+|\s*(?:x|\*)\s*\d+\s*$", "", piece, flags=re.I).strip()
                last = add(name, count)
            elif last in rows and re.search(r"(?<!\w)\d{1,3}\s*" + UNITS + rf"(?![\w{BANGLA}])|^\W*(?:qty|quantity)\W*\d", piece, re.I):
                last["count"] = last["count"] or count       # "Red Kurti M ache? Amar 2 ta lagbe"
            elif m := re.search(rf"(?<![\w{BANGLA}])([\w{BANGLA}]{{4}}.*?)\s+(?:ache|available|আছে)\b", piece, re.I):
                last = {"name": m.group(1).strip(), "count": None, "product_id": None, "about": ""}   # asked for, not sold here
    return [{"name": r["name"], "qty": r["count"] or 1, "product_id": r["product_id"]} for r in rows]


def parse_chat(text, products=()):
    text = unicodedata.normalize("NFC", clean(text))
    for word, n in NUMBER_WORDS.items():                     # "দুইটা" or "duita" -> "2 ta"
        text = re.sub(rf"(?<![\w{BANGLA}])(?:{unicodedata.normalize('NFC', word)})\s*(?:ta|ti|to|টা|টি|টো)(?![\w{BANGLA}])", f"{n} ta", text, flags=re.I)
    out = {"name": "", "phone": find_phone(text), "address": "", "items": [], "advance": 0}

    def after(labels):
        m = re.search(r"(?im)^\W*(?:" + labels + r")\s*[:\-=]\s*(.+)$", text)
        return m.group(1).strip() if m else ""

    out["name"] = after("customer name|name|nam|নাম")
    out["address"] = after("delivery address|address|addr|thikana|ঠিকানা")
    # "300 tk advance", but not "Total 890 tk, advance 300": there the number after the word is the advance
    word = r"[ \t]*(?:advance|অগ্রিম)(?![ \t]*[:=-]?[ \t]*" + TAKA + r"?[ \t]*\d{2})"
    m = re.search(MONEY + r"[ \t]*(?:tk|taka|টাকা)" + word, text, re.I) or \
        re.search(r"(?:advance|অগ্রিম)[^\d\n]{0,12}" + MONEY + r"(?![\d.,]*\d|\s*(?:%|" + UNITS + rf"(?![a-z{BANGLA}])))", text, re.I) or re.search(MONEY + word, text, re.I)
    if m:
        out["advance"] = number(m.group(1))
        text = text.replace(m.group(0), " ")                 # "300 tk advance" is not a product
    out["items"] = read_items(text, products)
    if not out["address"]:
        line = next((s for s in text.splitlines() if re.search(PLACES, s, re.I) and not re.match(r"^\W*\d+\s*x", s)), "")
        out["address"] = find_address(line, bool(read_items(line, products))) if line else ""
    return out


# ================================================================ supplier receipts (F06)
def parse_receipt(text, products=()):
    text = clean(text)
    rows, printed_total, supplier = [], 0.0, ""
    text = re.sub(r"\b[lI1]{1,2}(?=\s*(?:pcs|x)\b)", lambda m: "1" * len(m.group()), re.sub(r"\b(\d+)\s*p[ceo]s\b", r"\1 pcs", text))     # "ll pcs" is 11 pcs
    for line in (l.strip(" \t|;:.") for l in text.splitlines()):    # online text ends each line with a tab (\t)
        if not line or line.upper().startswith("DEMO ONLY"):     # the band on our sample pictures
            continue
        m = re.match(r"^\W*(?:grand\s*|net\s*)?total\b\D*" + MONEY + r"(?:/-)?$", line, re.I) or re.match(r"^মোট\D*" + MONEY, line)
        if m:
            printed_total = number(m.group(1))
            continue
        if re.match(r"^(?:sub|paid|cash|due|date|phone|mobile|tel|receipt|invoice|memo|vat|discount)\b", line, re.I):
            continue
        # name  quantity  [x]  unit price  [line total]
        m = re.match(r"^(?:\d{1,2}[.)]\s+)?(.*?[A-Za-z\u0980-\u09ff].*?)\s+(\d{1,5})\s*(?:pcs?|pieces?)?\s*[x×@*|]?\s*"
                     + TAKA + r"?\.?\s*" + MONEY + r"(?:\s*[=|]?\s*" + TAKA + r"?\.?\s*" + MONEY + r")?(?:/-)?\s*$", line, re.I)
        if m:
            name, qty, cost, total = m.group(1).strip(" |.-"), int(m.group(2)), number(m.group(3)), number(m.group(4))
            if total and qty and abs(qty * cost - total) > 0.5 and re.search(r"p[ceo]s$", name):       # the count stuck to the name: "Panjabi Q9pcs 765 6885"
                name, cost = re.sub(r"\s*\S+$", "", name), float(qty)
                qty = round(total / cost)
            if qty and total and abs(qty * cost - total) > 0.5 and abs(total / qty * 100 % 1) < 0.01:
                cost = round(total / qty, 2)                 # one misread digit: the line total corrects it
            if qty and cost:
                exact = [p for p in products if plain(p.label) == plain(name)]        # "Kurti 1" on a picture is Kurti L
                found = exact[0] if len(exact) == 1 else find_product(name, products)
                rows.append({"name": name, "qty": qty, "cost": cost, "product_id": found.id if found else None})
                continue
        if not supplier and not rows and re.search(r"[A-Za-z\u0980-\u09ff]{3}", line):
            supplier = re.sub(r"\s*\(DEMO\)$", "", line)[:80]       # our receipt pictures have this mark behind the name
    m = re.search(r"(?:receipt|invoice|memo)\s*(?:no|number|#)?\s*[:.#]*\s*([A-Z0-9-]*\d[A-Z0-9-]*)", text, re.I)
    total = round(sum(r["qty"] * r["cost"] for r in rows), 2)
    return {"items": rows, "supplier": supplier, "receipt_no": m.group(1) if m else "", "date": find_date(text),
            "total": total, "printed_total": printed_total, "text": text.strip(),
            "checked": bool(printed_total) and abs(total - printed_total) < 0.5}


# ================================================================ images
def prepare(data):
    """Make small, dark or faint images easier to read: grey, enlarged, dark text on white.
    Returns (image, was it dark)."""
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    if image.width * image.height > 40_000_000:
        raise ValueError("The image is too large.")
    image = ImageOps.grayscale(image.convert("RGB"))
    if image.width < 1400:
        size = min(1400 / image.width, 4)
        image = image.resize((round(image.width * size), round(image.height * size)), Image.LANCZOS)
    elif image.width > 2400:
        image.thumbnail((2400, 6000))
    dark = sum(image.resize((50, 50)).tobytes()) / 2500 < 110
    return ImageOps.autocontrast(ImageOps.invert(image) if dark else image, cutoff=1), dark


def engine():
    """Tesseract, at the place written in .env when Windows does not find it by itself."""
    import pytesseract
    if os.environ.get("TESSERACT_CMD"):
        pytesseract.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]
    return pytesseract


def ocr(image, language="eng", layout=6, more=""):
    """One Tesseract reading. Returns "" when the language is not installed."""
    pytesseract = engine()
    try:
        return pytesseract.image_to_string(image, lang=language, config=f"--psm {layout} {more}", timeout=60)
    except pytesseract.TesseractError:
        return ""


def tesseract(image, good_enough):
    """Free reading on this computer. Tries a few ways and keeps the best one."""
    best, best_score = "", -1
    for language, layout in (("eng", 6), ("ben+eng", 6), ("eng", 4), ("eng", 11)):
        text = ocr(image, language, layout)
        points = good_enough(text)
        if points > best_score:
            best, best_score = text, points
        if points >= 3:
            break
    return best


def amount_with_sign(image):
    """English reading turns the taka sign into 6, 8 or b: '\u09f3410.00' becomes '6410.00', which would be a wrong amount.
    So read just that number with the Bangla letters. If it starts with a Bangla letter
    and then an English digit, the first sign was \u09f3. A number in Bangla digits has no such sign, so it is left alone."""
    pytesseract = engine()
    words = pytesseract.image_to_data(image, config="--psm 6", output_type=pytesseract.Output.DICT, timeout=60)
    before = ("", "")                                        # the word to the left, and its line
    for word, x, y, w, h, *line in zip(*(words[k] for k in ("text", "left", "top", "width", "height", "block_num", "par_num", "line_num"))):
        fee = before[1] == line and re.search(r"fee|charge|balance", before[0], re.I)
        before = (word, line)
        if re.fullmatch(r"\S?[1-9][\d,]*\.\d\d", word) and h > 0 and not fee:
            part = image.crop((max(x - h, 0), y - h // 2, x + w + h, y + h + h // 2))
            small = part.resize((max(round(part.width * 48 / h), 1), max(round(part.height * 48 / h), 1)))
            if any(re.match(r"\W*[ট৳উত]\W*[0-9]", ocr(size, "ben", layout)) for size in (small, part) for layout in (7, 13)):
                return word[1:]
    return ""


def read_id(image, first, length):
    """Read the transaction ID at several sizes and keep the answer that most readings agree on."""
    votes = {}
    for width in (None, 1000, 800, 1200):
        if width:
            smaller = image.resize((width, round(image.height * width / image.width)))
            first = parse_payment(ocr(smaller))["txn_id"]
        if len(first) == length + 1:                         # an unclear sign is sometimes written twice: 0 as 'O0'
            first = next((first.replace(p, p[0], 1) for p in ("O0", "0O", "I1", "1I", "L1", "1L") if p in first), first)
        if first:
            same = same_word(first)
            votes.setdefault(same, []).append(first)
            if len(first) == length and len(votes[same]) == 2:
                break
    best = max(votes.values(), key=lambda v: (len(v[0]) == length, len(v)), default=[""])
    return max(best, key=best.count)


def repair_payment(text, image, dark):
    """Second look at the three things that images most often spoil."""
    if parse_payment(text)["provider"] == "Other" and dark:  # the coloured title bar of a dark screen
        from PIL import ImageOps
        text = ocr(ImageOps.invert(image.crop((0, 0, image.width, image.height // 4)))) + "\n" + text
    if not re.search(TAKA + r"\.?\s*\d|\d\s*" + TAKA, clean(text), re.I):    # English reading turns \u09f3 into 6
        found = amount_with_sign(image)
        # nothing is guessed: without a sure amount the owner types it
        text = f"৳{found}\n{text}" if found else re.sub(r"(?i)\b(amount|total)\b", "", text)
    fields = parse_payment(text)
    bangla = re.search("[\u0980-\u09ff]{3}", text)           # Bangla reading is weak with English codes
    txn_id = read_id(image, "" if bangla else fields["txn_id"], 8 if fields["provider"] == "Nagad" else 10)
    if txn_id and fields["txn_id"]:
        text = re.sub(re.escape(fields["txn_id"]), txn_id, clean(text), flags=re.I)
    elif txn_id:
        text += f"\nTransaction ID {txn_id}"
    return text


def score_payment(text):
    p = parse_payment(text)
    return bool(p["txn_id"]) + (p["amount"] > 0) + bool(p["paid_at"])


def score_receipt(text):
    r = parse_receipt(text)
    return 3 if r["checked"] else min(len(r["items"]), 2)


def score_chat(text):
    c = parse_chat(text)
    return bool(c["phone"]) + bool(c["name"]) + bool(c["items"])


def fix_taka_sign(text):
    """Online reading often shows ৳ as another money sign: '₺6,890.50' is really '৳6,890.50'.
    Only a sign at the start of a line (or after Amount / Total) is changed. The number itself is never changed."""
    return re.sub(r"(?im)^((?:amount|total)?[\s:]*)[₺₹$€£₸฿Б]\s*(?=[1-9][\d,]*\.\d\d)", r"\1৳", text)


def read_image(data, score, online=False):
    """Returns (text, message). Reads online when the owner allows it, and on this computer when that is not enough.
    The message says why nothing was read. It is empty when there is text."""
    text, why = "", "" if online else "Online reading is off. You can turn it on in Settings."
    if online:
        from common.apis import ApiError, cloud_ocr
        try:
            text = fix_taka_sign(cloud_ocr(data))
        except ApiError as error:
            why = str(error)                                 # keep the reason, then try Tesseract
        except Exception:                                    # not an image, or far too large. The next lines tell the owner
            pass
    try:
        image, dark = prepare(data)
    except Exception:
        return "", "That file is not a readable image."
    try:
        if score(text) < 3:                                  # something is missing, so this computer reads it too
            local = tesseract(image, score)
            if not text or score(local) > score(text):
                text = local
        if not text.strip():
            return "", (why or "No text was found.") + " Paste the text instead."
        return (repair_payment(text, image, dark) if score is score_payment else text), ""
    except Exception as error:
        if text:
            return text, ""                                  # online text without the second look
        missing = "Tesseract" in type(error).__name__
        reason = why or ("No text was found." if missing else "That image could not be read.")
        return "", reason + " Paste the text instead."
