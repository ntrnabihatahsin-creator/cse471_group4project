"""Read with AI: Gemini is always faked here. It may help our own reader, but never save, and never slip in its own numbers."""
import io
import json

import pytest
from PIL import Image

from common import extract
from common.models import User
from common.testing import everything, Reply, says
from module1.f02_payments import ai_reader

from app import db

SMS = "You have received Tk 700.00 from 01711111111. Fee Tk 5.00. TrxID KEEP12345A at 22/12/2026 14:30"


def found(**more):
    return dict(dict(item=1, txn_id="KEEP12345A", amount="700.00", wallet="bKash", sender="", paid_at=""), **more)


def answer(*rows):
    return [says(json.dumps({"payments": list(rows)}))]


def picture():
    out = io.BytesIO()
    Image.new("RGB", (60, 60), "white").save(out, "PNG")
    return out.getvalue()


def read(shop, text="", images=(), **more):
    data = dict(dict(ai="1", source="buyer", text=text, images=[(io.BytesIO(data), f"{n}.png") for n, data in enumerate(images)]), **more)
    reply = shop.post("/payments/read", data=data, follow_redirects=True)
    assert reply.status_code == 200
    return reply.text


@pytest.fixture
def our_reader(monkeypatch):
    """our_reader(text) plays our own image reader."""
    return lambda text, problem="": monkeypatch.setattr(extract, "read_image", lambda *a, **k: (text, problem))


def test_both_readers_agree_and_nothing_is_saved(shop, gemini):
    before = everything()
    sent = gemini(answer(found()))
    page = read(shop, SMS)
    assert "Both readers found the same transaction ID and amount." in page and "Check before saving" in page
    assert everything() == before
    assert len(sent) == 1 and sent[0]["store"] is False and "tools" not in sent[0]
    assert sent[0]["response_format"]["schema"] == ai_reader.ANSWER


@pytest.mark.parametrize("phone", ["01711111111", "+8801711111111", "01711-111111", "০১৭১১১১১১১১", "017111111115", "+880 1711-111111",
                                   "880 1711 111111", "+880-1711-111111", "0 1711111111", "008801711111111", "+88 01711 111111"])
def test_phone_numbers_in_a_message_are_not_sent(shop, gemini, phone):
    sent = gemini(answer(found()))
    read(shop, SMS.replace("01711111111", phone))
    text = sent[0]["input"][0]["content"][1]["text"]
    assert "[phone number]" in text and "1711" not in text and "1111" not in text and "KEEP12345A" in text and "700.00" in text


def test_a_number_that_is_not_in_the_message_is_thrown_away(shop, gemini):
    gemini(answer(found(txn_id="FAKE99999Z", amount="7123")))
    page = read(shop, SMS)
    assert "FAKE99999Z" not in page and "7123" not in page
    assert "could not confirm the transaction ID" in page and "could not confirm the amount" in page
    assert 'value="KEEP12345A"' in page and 'value="700.0"' in page


def test_a_wrong_choice_inside_the_message_is_pointed_out(shop, gemini):
    gemini(answer(found(amount="5.00")))
    page = read(shop, SMS)
    assert "disagree on the amount: ours is 700.0, the AI&#39;s is 5.0." in page and 'value="700.0"' in page


def test_a_screenshot_goes_to_the_ai_and_a_different_id_is_shown(shop, gemini, our_reader):
    our_reader("Nagad Amount Tk 550.00 TxnID KHSDNSIP 15/07/2026 18:17")
    sent = gemini(answer(found(txn_id="KH5DNSIP", amount="Tk. 550", wallet="Nagad")))
    page = read(shop, images=[picture()])
    assert sent[0]["input"][0]["content"][1]["type"] == "image" and sent[0]["input"][0]["content"][1]["mime_type"] == "image/jpeg"
    assert "ours is KHSDNSIP, the AI&#39;s is KH5DNSIP." in page and "Check this one" in page
    assert 'value="KH5DNSIP"' in page and "disagree on the amount" not in page


def test_the_ai_fills_in_what_our_reader_could_not_read(shop, gemini, our_reader):
    our_reader("", "No text was found.")
    gemini(answer(found(sender="+880 1711-111111", paid_at="2026-12-22 14:30")))
    page = read(shop, images=[picture()])
    assert "Only the AI could read the transaction ID." in page and "Only the AI could read the amount." in page
    assert all(f'value="{value}"' in page for value in ("KEEP12345A", "700.0", "01711111111", "2026-12-22T14:30"))


def test_each_answer_goes_to_its_own_item(shop, gemini):
    other = "You have received Tk 90.00 from 01822222222. TrxID OTHER1234B at 23/12/2026 10:00"
    gemini(answer(found(item=2, txn_id="OTHER1234B", amount="90"), found(item=1), found(item=7)))
    assert read(shop, SMS + "\n\n" + other).count("Both readers found the same") == 2
    gemini(answer(found(item=1)))                                                 # one item is missing from the answer
    page = read(shop, SMS + "\n\n" + other)
    assert page.count("Both readers found the same") == 1 and page.count("could not confirm the transaction ID") == 1


@pytest.mark.parametrize("reply, message", [
    (Reply(code=429), "limit reached"), (Reply(code=401), "refused access"), ([], "unreadable answer"), ([says("Hello")], "unreadable answer"),
    ([says("[]")], "unreadable answer"), ([says('{"payments": [{"amount": "1"}]}')], "unreadable answer"), ([{"type": "model_output"}], "unreadable answer"),
    ([{"type": "model_output", "content": "hi"}], "unreadable answer"), ([{"type": "model_output", "content": ["x"]}], "unreadable answer")])
def test_when_the_ai_fails_our_own_reading_stays(shop, gemini, reply, message):
    gemini(reply)
    page = read(shop, SMS)
    assert message in page and "read without AI" in page and 'value="KEEP12345A"' in page


@pytest.mark.parametrize("wrong", [dict(txn_id=None, amount=None, wallet=None), dict(txn_id="<b>x</b>", amount="-", wallet="Bank"), dict(amount=700, sender=5, paid_at=7)])
def test_odd_fields_do_not_break_the_page(shop, gemini, our_reader, wrong):
    our_reader("Nagad Amount Tk 550.00 TxnID KHSDNSIP")
    gemini(answer(found(**wrong)))
    page = read(shop, images=[picture()])
    assert "Check before saving" in page and "<b>x</b>" not in page


def test_a_file_that_is_not_an_image_and_an_empty_result(shop, gemini, our_reader):
    db.session.get(User, shop.uid).cloud_ocr = True
    db.session.commit()
    for ai in ("1", ""):                                                          # with AI and without: no crash, and nothing is sent
        assert "not a readable image" in read(shop, images=[b"not an image"], ai=ai)
    our_reader("", "No text was found.")
    gemini(answer(found(txn_id="", amount="")))
    assert "Screenshots that could not be read: 1." in read(shop, images=[picture()])
    gemini(answer(found(), found(item=2, txn_id="", amount="")))
    page = read(shop, images=[picture(), picture()])                              # one of two is missing, and the owner is told
    assert "Screenshots that could not be read: 1." in page and 'value="KEEP12345A"' in page


def test_two_payments_in_one_screenshot_are_never_mixed(shop, gemini, our_reader):
    our_reader("bKash Tk 700.00 TrxID KEEP12345A 22/12/2026 14:30 Tk 90.00 TrxID OTHER1234B")
    gemini(answer(found(), found(txn_id="OTHER1234B", amount="90")))
    page = read(shop, images=[picture()])
    assert 'value="KEEP12345A"' in page and 'value="700.0"' in page and "Both readers found the same" in page


def test_numbers_that_are_not_phone_numbers_are_kept():
    text = "from 01711111111 5.00 fee, ID 1712345678, 22/12/2026 14:30, Tk 10,100.00"
    assert ai_reader.PHONE.sub("[x]", text) == "from [x] 5.00 fee, ID 1712345678, 22/12/2026 14:30, Tk 10,100.00"


def test_the_normal_form_never_uses_the_ai(shop, gemini):
    sent = gemini()
    page = read(shop, SMS, ai="")
    assert sent == [] and 'value="KEEP12345A"' in page and "Both readers" not in page
    form = shop.get("/payments").text
    assert form.count('name="ai" value="1"') == 1 and "people at Google may read them" in form
