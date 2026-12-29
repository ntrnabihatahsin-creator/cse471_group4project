"""The external APIs. Keys come from environment variables (.env), never from the code.

Google Forms API   F01   read_form()     import orders
OCR.space API      F02   cloud_ocr()     read screenshots and receipts (or Google Vision, if its key is set)
Brevo API          F10   send_email()    alerts and the monthly report
Google Sheets API  F12   write_sheet()   export the report
Gemini API         Ask AI  ask_gemini()  choose a function and explain its figures. Also reads payments (F02)
"""
import base64
import io
import json
import os
import time
from urllib.parse import quote

import requests


class ApiError(Exception):
    """A short message that is safe to show to the owner."""


class Busy(ApiError):
    """The service is overloaded for a moment (error 503)."""


def call(name, method, url, **options):
    """Every request goes through here: one timeout, one kind of error."""
    try:
        reply = requests.request(method, url, timeout=25, **options)
    except requests.RequestException:
        raise ApiError(f"{name} could not be reached. Check the internet connection.")
    if reply.status_code in (401, 403):
        raise ApiError(f"{name} refused access. Check the key and that the file is shared with the service account.")
    if reply.status_code == 404:
        raise ApiError(f"{name} did not find that ID.")
    if reply.status_code == 429:
        raise ApiError(f"{name} free limit reached. Try again later.")
    if reply.status_code == 503:
        raise Busy(f"{name} is busy. Please try again in a minute.")
    if not reply.ok:
        raise ApiError(f"{name} returned error {reply.status_code}.")
    try:
        return reply.json() if reply.content else {}
    except ValueError:
        raise ApiError(f"{name} sent an unreadable answer.")


def connected():
    """Which keys are set. Shown on the Settings page."""
    google = bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT"))
    return {"Google Forms": google, "Google Sheets": google, "Brevo email": bool(os.environ.get("BREVO_API_KEY")),
            "AI assistant": bool(os.environ.get("GEMINI_API_KEY")),
            "Online image reading": bool(os.environ.get("OCRSPACE_API_KEY") or os.environ.get("GOOGLE_VISION_KEY"))}


# ================================================================ image reading
def shrink(data, limit=1_000_000):
    """OCR.space accepts at most 1 MB on the free plan."""
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    image.thumbnail((2200, 3200))
    for quality in (90, 75, 60, 40):
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality)
        if out.tell() < limit:
            break
    return out.getvalue()


def cloud_ocr(data):
    data = shrink(data)
    if os.environ.get("GOOGLE_VISION_KEY"):
        body = {"requests": [{"image": {"content": base64.b64encode(data).decode()},
                              "features": [{"type": "DOCUMENT_TEXT_DETECTION"}]}]}
        reply = call("Google Vision", "POST", "https://vision.googleapis.com/v1/images:annotate", json=body,
                     headers={"x-goog-api-key": os.environ["GOOGLE_VISION_KEY"]})
        return (reply.get("responses") or [{}])[0].get("fullTextAnnotation", {}).get("text", "")
    if not os.environ.get("OCRSPACE_API_KEY"):
        raise ApiError("Online image reading is not connected.")
    reply = call("OCR.space", "POST", "https://api.ocr.space/parse/image",
                 headers={"apikey": os.environ["OCRSPACE_API_KEY"]}, files={"file": ("image.jpg", data, "image/jpeg")},
                 data={"OCREngine": "2", "isTable": "true", "scale": "true"})
    if reply.get("IsErroredOnProcessing"):
        raise ApiError("OCR.space could not read that image.")
    return "\n".join(r.get("ParsedText", "") for r in reply.get("ParsedResults") or [])


# ================================================================ Google Forms and Sheets
def google_headers(scope):
    """Signs in as the service account (a robot Google account made for this website)."""
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    value = os.environ.get("GOOGLE_SERVICE_ACCOUNT", "")
    if not value:
        raise ApiError("Google is not connected. Add GOOGLE_SERVICE_ACCOUNT.")
    try:
        if value.lstrip().startswith("{"):
            info = json.loads(value)                         # the JSON itself (online)
        else:
            with open(value, encoding="utf-8") as file:      # or the path of the JSON file (laptop)
                info = json.load(file)
        account = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/" + s for s in scope])
        account.refresh(Request())
    except Exception:
        raise ApiError("Google sign-in failed. Check GOOGLE_SERVICE_ACCOUNT.")
    return {"Authorization": "Bearer " + account.token}


FORM_FIELDS = {  # which word in the question title means which field
    "phone": ("phone", "mobile", "number", "ফোন", "মোবাইল"), "address": ("address", "ঠিকানা"),
    "qty": ("quantity", "qty", "how many", "পরিমাণ"), "product": ("product", "item", "sku", "পণ্য"),
    "advance": ("advance", "অগ্রিম"), "name": ("name", "নাম")}


def read_form(form_id):
    """Returns [{id, name, phone, address, product, qty, advance}]. Questions are recognised by their titles."""
    headers = google_headers(["forms.body.readonly", "forms.responses.readonly"])
    url = "https://forms.googleapis.com/v1/forms/" + quote(form_id, safe="")
    form = call("Google Forms", "GET", url, headers=headers)
    questions = {}
    for item in form.get("items", []):
        title = item.get("title", "").lower()
        question_id = item.get("questionItem", {}).get("question", {}).get("questionId")
        for field, words in FORM_FIELDS.items():
            if question_id and field not in questions.values() and any(w in title for w in words):
                questions[question_id] = field
                break
    rows, page = [], ""
    while True:
        reply = call("Google Forms", "GET", url + "/responses", headers=headers, params={"pageToken": page} if page else {})
        for response in reply.get("responses", []):
            row = dict.fromkeys(FORM_FIELDS, "")
            row["id"] = response["responseId"]
            for question_id, answer in response.get("answers", {}).items():
                values = [a.get("value", "") for a in answer.get("textAnswers", {}).get("answers", [])]
                if question_id in questions:
                    row[questions[question_id]] = ", ".join(values)
            rows.append(row)
        page = reply.get("nextPageToken")
        if not page:
            return rows


def write_sheet(sheet_id, tab, rows):
    """Writes rows into one tab of the owner's sheet. Other tabs are never touched."""
    headers = google_headers(["spreadsheets"])
    url = "https://sheets.googleapis.com/v4/spreadsheets/" + quote(sheet_id, safe="")
    sheet = call("Google Sheets", "GET", url, headers=headers, params={"fields": "sheets.properties.title"})
    if tab not in [s["properties"]["title"] for s in sheet.get("sheets", [])]:
        call("Google Sheets", "POST", url + ":batchUpdate", headers=headers,
             json={"requests": [{"addSheet": {"properties": {"title": tab}}}]})
    area = quote(f"'{tab}'!A1:Z5000", safe="")
    call("Google Sheets", "POST", f"{url}/values/{area}:clear", headers=headers)
    call("Google Sheets", "PUT", f"{url}/values/" + quote(f"'{tab}'!A1", safe=""), headers=headers,
         params={"valueInputOption": "RAW"}, json={"values": rows})
    return "https://docs.google.com/spreadsheets/d/" + quote(sheet_id, safe="")


# ================================================================ email
def send_email(to, subject, html):
    if not os.environ.get("BREVO_API_KEY") or not os.environ.get("BREVO_SENDER"):
        raise ApiError("Email is not connected. Add BREVO_API_KEY and BREVO_SENDER.")
    reply = call("Brevo", "POST", "https://api.brevo.com/v3/smtp/email", headers={"api-key": os.environ["BREVO_API_KEY"]},
                 json={"sender": {"email": os.environ["BREVO_SENDER"], "name": "ReconcileX"}, "to": [{"email": to}],
                       "subject": subject, "htmlContent": html})
    return reply.get("messageId", "sent")


# ================================================================ AI assistant
def ask_gemini(steps, tools, rules, answer=None):
    """One question to Gemini. Returns its steps: function calls it wants us to run, or the final text.
    store=False: the conversation is not kept for later, so every request carries all steps so far.
    answer: the fields that the final text must have, as a JSON schema. Read with AI uses it."""
    if not os.environ.get("GEMINI_API_KEY"):
        raise ApiError("The AI assistant is not connected. Add GEMINI_API_KEY.")
    body = {"model": os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite", "store": False, "system_instruction": rules, "input": steps}
    if tools:
        body["tools"] = tools
    if answer:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": answer}
    request = dict(headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body)
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    try:
        reply = call("Gemini", "POST", url, **request)
    except Busy:                                             # wait a moment and try once more. A question saves nothing, so this is safe
        time.sleep(2)
        reply = call("Gemini", "POST", url, **request)
    return [step for step in reply.get("steps") or [] if step.get("type") not in ("user_input", "function_result")]
