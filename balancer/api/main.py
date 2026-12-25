"""App API: learning content, questionnaires and sample data. Stores nothing."""
import json
import os
import random

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

CONTENT = json.load(open(os.environ.get("CONTENT_FILE", "/content/scams.json"), encoding="utf-8"))
SCAMS = {s["id"]: s for s in CONTENT["scams"]}

NAMES = {
    "ur": ["احمد رضا", "فاطمہ نور", "بلال حسین", "عائشہ خان", "عمران علی", "زینب ملک", "حمزہ شیخ", "مریم اقبال"],
    "en": ["Ahmed Raza", "Fatima Noor", "Bilal Hussain", "Ayesha Khan", "Imran Ali", "Zainab Malik", "Hamza Sheikh", "Maryam Iqbal"],
}
RELATIVES = {"ur": ["علی", "حسن", "اسامہ", "سعد", "فہد"], "en": ["Ali", "Hassan", "Usama", "Saad", "Fahad"]}
BANKS = {"ur": ["نمونہ بینک", "مثال بینک", "آزمائشی بینک"], "en": ["Sample Bank", "Example Bank", "Practice Bank"]}

app = FastAPI(title="Jhoot Call API")
# The website may be hosted anywhere, so any page may read this public content.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])


def digits(n):
    return "".join(random.choice("0123456789") for _ in range(n))


GENERATORS = {
    "name": lambda lang: random.choice(NAMES[lang]),
    "relative_name": lambda lang: random.choice(RELATIVES[lang]),
    "bank": lambda lang: random.choice(BANKS[lang]),
    "account_number": lambda lang: digits(14),
    "card_last4": lambda lang: digits(4),
    "otp": lambda lang: digits(6),
    "cnic": lambda lang: f"{digits(5)}-{digits(7)}-{digits(1)}",
    "wallet_number": lambda lang: "0300" + digits(7),
    "tracking_number": lambda lang: "PK" + digits(9),
    "prize_amount": lambda lang: "25000",
    "customs_fee": lambda lang: str(random.choice([3500, 4800, 6200])),
    "demand_amount": lambda lang: "50000",
}


def scam_or_404(scam_id):
    if scam_id not in SCAMS:
        raise HTTPException(404, "unknown scam")
    return SCAMS[scam_id]


def text(scam, lang):
    """The scam's app-facing text in Urdu (default) or English."""
    return scam["en"] if lang == "en" else scam


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/learn")
def learn(lang: str = "ur"):
    return CONTENT["how_scams_work_en" if lang == "en" else "how_scams_work"]


@app.get("/scams")
def scams(lang: str = "ur"):
    return [
        {"id": s["id"], "title": text(s, lang)["title"], "summary": text(s, lang)["summary"]}
        for s in CONTENT["scams"]
    ]


@app.get("/scams/{scam_id}")
def scam(scam_id: str, lang: str = "ur"):
    s = scam_or_404(scam_id)
    t = text(s, lang)
    return {"id": s["id"], "title": t["title"], "summary": t["summary"], "learn": t["learn"]}


@app.get("/scams/{scam_id}/sample")
def sample(scam_id: str, lang: str = "ur"):
    s = scam_or_404(scam_id)
    lang = "en" if lang == "en" else "ur"
    return {f: GENERATORS[f](lang) for f in s["sample_fields"]}


@app.get("/scams/{scam_id}/questionnaire")
def questionnaire(scam_id: str, lang: str = "ur"):
    return text(scam_or_404(scam_id), lang)["questionnaire"]


@app.get("/scams/{scam_id}/call")
def call(scam_id: str):
    """The code the app puts in its call address: /call/<code>."""
    return {"code": scam_or_404(scam_id)["code"]}
