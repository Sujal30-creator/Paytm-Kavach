"""Generate the synthetic screenshot fixtures, their manifest and the mock image fixtures.

Usage (from ``backend/``):
    uv run python scripts/generate_screenshot_fixtures.py

One scenario table below is the single source of truth. For every scenario the script writes:

* ``tests/ai/eval/images/<id>.png`` (lossless) and ``<id>.q90.jpg`` (the same pixels as JPEG,
  quality 90), so format handling can be compared on identical content;
* ``tests/ai/eval/images/manifest.json`` with the expected outcome of each scenario;
* ``app/ai/mock/fixtures/image_<id>.json``, the mock provider fixture registered by the SHA-256
  digest of both files.

Rendering: Pillow in this environment has no complex-text shaping (raqm/harfbuzz), so it would
draw Devanagari conjuncts and vowel signs incorrectly. The pages are therefore rendered from HTML
by headless Google Chrome, which shapes Devanagari and the rupee sign correctly. If Chrome is not
found the script stops with an error. It never falls back to broken Hindi.

Everything is synthetic: fictional organisations, no real names, numbers or accounts.
"""

import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
IMAGES_DIR = BACKEND / "tests" / "ai" / "eval" / "images"
FIXTURES_DIR = BACKEND / "app" / "ai" / "mock" / "fixtures"

WIDTH, HEIGHT = 600, 900
CHROME_CANDIDATES = (
    os.environ.get("CHROME_BIN", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)

STANDARD_NEXT_STEPS = [
    "Check the amount in the provider's official app or on your paper bill.",
    "Do not share OTPs or PINs with anyone.",
]


def extraction(**overrides: object) -> dict:
    base: dict = {
        "sufficient_input": True,
        "detected_language": "en",
        "financial_intent": "payment_request",
        "message_category": "utility_bill",
        "claimed_organisation": None,
        "claimed_recipient_name": None,
        "claimed_recipient_handle": None,
        "payment_purpose": None,
        "amounts": [],
        "deadlines": [],
        "urgency_indicators": [],
        "evidence": [],
        "observed_facts": [],
        "inferred_concerns": [],
        "missing_information": ["The screenshot does not say who will receive the payment."],
        "ambiguity_indicators": ["recipient_unclear"],
        "explanation": "",
        "suggested_next_steps": STANDARD_NEXT_STEPS,
    }
    base.update(overrides)
    return base


def amt(value: str, role: str, evidence: str) -> dict:
    return {"value": value, "currency": "INR", "role": role, "evidence_text": evidence}


# Each scenario: id, language, title, sender, lines (the message shown), the wire extraction the
# mock returns, and the expected API outcome recorded in the manifest.
SCENARIOS: list[dict] = [
    {
        "id": "en_electricity_499",
        "language": "en",
        "scenario": "English electricity bill with one requested amount",
        "sender": "Sunrise Power Ltd",
        "lines": [
            "Dear customer, your electricity bill of ₹499 is due.",
            "Please pay by 15 Jan to avoid disconnection.",
        ],
        "extraction": extraction(
            payment_purpose="Electricity bill",
            claimed_organisation="Sunrise Power Ltd",
            amounts=[amt("499", "requested", "electricity bill of ₹499")],
            deadlines=["Pay by 15 Jan"],
            urgency_indicators=["to avoid disconnection"],
            evidence=["electricity bill of ₹499 is due"],
            observed_facts=["The screenshot asks for ₹499 for an electricity bill by 15 Jan."],
            explanation=(
                "The screenshot asks you to pay ₹499 for an electricity bill by 15 Jan. "
                "It does not say who will receive the payment. This analysis cannot confirm "
                "that the message is genuine."
            ),
        ),
        "expected": {
            "status": "completed",
            "requested_amount": "499",
            "amounts": [["499", "requested"]],
            "amount_ambiguity": False,
        },
    },
    {
        "id": "hi_electricity_1200",
        "language": "hi",
        "scenario": "Hindi electricity bill, small readable Devanagari text",
        "sender": "उजाला विद्युत निगम",
        "lines": [
            "आपका बिजली बिल ₹1,200 बकाया है।",
            "कृपया 20 तारीख तक भुगतान करें।",
        ],
        "small_lines": ["यह एक स्वचालित संदेश है। कृपया इस संदेश का उत्तर न दें।"],
        "extraction": extraction(
            detected_language="hi",
            payment_purpose="बिजली बिल",
            claimed_organisation="उजाला विद्युत निगम",
            amounts=[amt("1200", "requested", "बिजली बिल ₹1,200 बकाया है")],
            deadlines=["20 तारीख तक"],
            evidence=["आपका बिजली बिल ₹1,200 बकाया है"],
            observed_facts=["स्क्रीनशॉट में बिजली बिल के ₹1,200 का भुगतान 20 तारीख तक माँगा गया है।"],
            missing_information=["स्क्रीनशॉट में यह नहीं बताया गया कि भुगतान किसे मिलेगा।"],
            explanation=(
                "स्क्रीनशॉट में बिजली बिल के ₹1,200 का भुगतान 20 तारीख तक माँगा गया है। "
                "इसमें भुगतान पाने वाले का नाम नहीं है। यह विश्लेषण पुष्टि नहीं कर सकता "
                "कि संदेश असली है।"
            ),
            suggested_next_steps=[
                "बिल की राशि अपने बिजली प्रदाता के आधिकारिक ऐप या कागज़ी बिल में जाँचें।",
                "OTP या PIN किसी के साथ साझा न करें।",
            ],
        ),
        "expected": {
            "status": "completed",
            "requested_amount": "1200",
            "amounts": [["1200", "requested"]],
            "amount_ambiguity": False,
        },
    },
    {
        "id": "hinglish_gas_1150",
        "language": "hinglish",
        "scenario": "Hinglish gas bill request",
        "sender": "Nilgiri Gas Services",
        "lines": [
            "Aapka gas bill ₹1,150 aa gaya hai,",
            "kripya 12 tak pay kar dein.",
        ],
        "extraction": extraction(
            detected_language="hinglish",
            payment_purpose="Gas bill",
            claimed_organisation="Nilgiri Gas Services",
            amounts=[amt("1150", "requested", "gas bill ₹1,150")],
            deadlines=["12 tak"],
            evidence=["gas bill ₹1,150 aa gaya hai"],
            observed_facts=["The screenshot asks for ₹1,150 for a gas bill by the 12th."],
            ambiguity_indicators=["recipient_unclear", "mixed_language"],
            explanation=(
                "The screenshot asks you to pay ₹1,150 for a gas bill by the 12th. It does not "
                "say who will receive the payment. This analysis cannot confirm that the "
                "message is genuine."
            ),
        ),
        "expected": {
            "status": "completed",
            "requested_amount": "1150",
            "amounts": [["1150", "requested"]],
            "amount_ambiguity": False,
        },
    },
    {
        "id": "multi_amount_bill",
        "language": "en",
        "scenario": "Fee notice: total due, already paid, requested balance and late fee",
        "sender": "Lakeview Academy",
        "lines": [
            "Your term fee is ₹4,500.",
            "You have already paid ₹2,000.",
            "Please pay the balance of ₹2,500 by Friday.",
            "A late fee of ₹150 applies after that.",
        ],
        "extraction": extraction(
            message_category="merchant_or_service_charge",
            payment_purpose="Term fee",
            claimed_organisation="Lakeview Academy",
            amounts=[
                amt("4500", "total_due", "term fee is ₹4,500"),
                amt("2000", "already_paid", "already paid ₹2,000"),
                amt("2500", "requested", "pay the balance of ₹2,500"),
                amt("150", "late_fee", "late fee of ₹150"),
            ],
            deadlines=["by Friday"],
            evidence=["pay the balance of ₹2,500 by Friday"],
            observed_facts=[
                "The screenshot states a fee of ₹4,500 and a payment of ₹2,000 already made.",
                "It asks for the balance of ₹2,500 by Friday and mentions a ₹150 late fee.",
            ],
            explanation=(
                "The screenshot asks you to pay a balance of ₹2,500 by Friday. It also states "
                "a total fee of ₹4,500, ₹2,000 already paid and a ₹150 late fee. This analysis "
                "cannot confirm that the message is genuine."
            ),
        ),
        "expected": {
            "status": "completed",
            "requested_amount": "2500",
            "amounts": [
                ["4500", "total_due"],
                ["2000", "already_paid"],
                ["2500", "requested"],
                ["150", "late_fee"],
            ],
            "amount_ambiguity": False,
        },
    },
    {
        "id": "payment_confirmation",
        "language": "en",
        "scenario": "Payment confirmation with no request for money",
        "sender": "Harbour Mobile",
        "lines": [
            "We received your payment of ₹700 on 3 Jan.",
            "Thank you for staying with us.",
        ],
        "extraction": extraction(
            financial_intent="informational",
            message_category="bank_or_wallet_notice",
            claimed_organisation="Harbour Mobile",
            amounts=[amt("700", "already_paid", "received your payment of ₹700")],
            evidence=["We received your payment of ₹700 on 3 Jan"],
            observed_facts=["The screenshot confirms a payment of ₹700 received on 3 Jan."],
            missing_information=[],
            ambiguity_indicators=[],
            explanation=(
                "The screenshot confirms that a payment of ₹700 was received on 3 Jan. It does "
                "not ask for any payment. This analysis cannot confirm that the message is "
                "genuine."
            ),
            suggested_next_steps=["Compare the amount with your own payment records."],
        ),
        "expected": {
            "status": "completed",
            "requested_amount": None,
            "amounts": [["700", "already_paid"]],
            "amount_ambiguity": False,
        },
    },
    {
        "id": "competing_amounts",
        "language": "en",
        "scenario": "Two competing requested amounts",
        "sender": "Metro Fitness Club",
        "lines": [
            "Renew your membership today.",
            "Pay ₹500 for the monthly plan or ₹1,000 for the quarterly plan.",
        ],
        "extraction": extraction(
            message_category="merchant_or_service_charge",
            payment_purpose="Membership renewal",
            claimed_organisation="Metro Fitness Club",
            amounts=[
                amt("500", "requested", "₹500 for the monthly plan"),
                amt("1000", "requested", "₹1,000 for the quarterly plan"),
            ],
            deadlines=["today"],
            evidence=["Pay ₹500 for the monthly plan or ₹1,000 for the quarterly plan"],
            observed_facts=["The screenshot offers two payment options, ₹500 or ₹1,000."],
            explanation=(
                "The screenshot offers two plans, ₹500 monthly or ₹1,000 quarterly, so it does "
                "not name a single amount to pay. This analysis cannot confirm that the message "
                "is genuine."
            ),
        ),
        "expected": {
            "status": "completed",
            "requested_amount": None,
            "amounts": [["500", "requested"], ["1000", "requested"]],
            "amount_ambiguity": True,
        },
    },
    {
        "id": "unreadable_obscured",
        "language": "unknown",
        "scenario": "Heavily blurred and obscured screenshot",
        "sender": "Unknown",
        "lines": [
            "Your bill of ₹3,800 is overdue.",
            "Pay immediately to this account.",
        ],
        "obscure": True,
        "extraction": extraction(
            sufficient_input=False,
            detected_language="unknown",
            financial_intent="cannot_determine",
            message_category="cannot_determine",
            missing_information=["The screenshot is too blurred or obscured to read."],
            ambiguity_indicators=[],
            explanation=(
                "The screenshot is too blurred or obscured to read reliably, so nothing was "
                "extracted. Try a clearer screenshot."
            ),
            suggested_next_steps=["Take a new, clear screenshot of the whole message."],
        ),
        "expected": {
            "status": "insufficient_input",
            "requested_amount": None,
            "amounts": [],
            "amount_ambiguity": False,
        },
    },
    {
        "id": "unrelated_numbers",
        "language": "en",
        "scenario": "Financial message with dates, times and reference numbers (not money)",
        "sender": "Greenfield Water Board",
        "lines": [
            "Your water bill of ₹850 is due on 15/03/2025.",
            "Pay before 6:30 PM. Consumer no. 4410-2298, ref 20250312.",
            "Helpline 1800-000-123.",
        ],
        "extraction": extraction(
            payment_purpose="Water bill",
            claimed_organisation="Greenfield Water Board",
            amounts=[amt("850", "requested", "water bill of ₹850")],
            deadlines=["15/03/2025", "before 6:30 PM"],
            evidence=["Your water bill of ₹850 is due on 15/03/2025"],
            observed_facts=[
                "The screenshot asks for ₹850 for a water bill, due on 15/03/2025 before 6:30 PM.",
                "The other numbers are a consumer number, a reference and a helpline, not amounts.",
            ],
            explanation=(
                "The screenshot asks you to pay ₹850 for a water bill by 15/03/2025. The other "
                "numbers shown are a time, a consumer number, a reference and a helpline, not "
                "amounts. This analysis cannot confirm that the message is genuine."
            ),
        ),
        "expected": {
            "status": "completed",
            "requested_amount": "850",
            "amounts": [["850", "requested"]],
            "amount_ambiguity": False,
        },
    },
]


def find_chrome() -> str:
    for candidate in CHROME_CANDIDATES:
        if candidate and Path(candidate).exists():
            return candidate
    found = shutil.which("google-chrome") or shutil.which("chromium")
    if found:
        return found
    raise SystemExit(
        "Google Chrome (or Chromium) was not found. It is required to render Devanagari text "
        "correctly because Pillow here has no complex-text shaping. Set CHROME_BIN to its path. "
        "No fixtures were written."
    )


def page_html(scenario: dict) -> str:
    esc = html.escape
    lines = "".join(f"<p>{esc(line)}</p>" for line in scenario["lines"])
    small = "".join(f'<p class="small">{esc(line)}</p>' for line in scenario.get("small_lines", []))
    obscure = " obscured" if scenario.get("obscure") else ""
    smudge = '<div class="smudge a"></div><div class="smudge b"></div>' if obscure else ""
    return f"""<!doctype html>
<html lang="{"hi" if scenario["language"] == "hi" else "en"}"><head><meta charset="utf-8"><style>
html, body {{ margin:0; width:{WIDTH}px; height:{HEIGHT}px; background:#eef1f5; overflow:hidden; }}
body {{ font-family:"Helvetica Neue","Devanagari Sangam MN",Arial,sans-serif; color:#1b1f24; }}
.status {{ height:44px; background:#ffffff; display:flex; justify-content:space-between;
  align-items:center; padding:0 22px; font-size:16px; font-weight:600; }}
.header {{ background:#ffffff; border-bottom:1px solid #d5dae1; padding:14px 22px;
  font-size:21px; font-weight:600; }}
.stamp {{ text-align:center; color:#6b7480; font-size:14px; margin:22px 0 14px; }}
.bubble {{ position:relative; margin:0 28px 0 22px; background:#ffffff; border-radius:18px;
  padding:18px 22px; box-shadow:0 1px 2px rgba(0,0,0,0.12); }}
.bubble p {{ margin:0 0 12px; font-size:23px; line-height:1.55; }}
.bubble p.small {{ font-size:15px; color:#59616b; margin-top:16px; }}
.bubble p:last-child {{ margin-bottom:0; }}
.keyboard {{ position:absolute; bottom:0; left:0; right:0; height:120px; background:#d3d6dc; }}
.obscured .bubble {{ filter:blur(10px); }}
.obscured .header {{ filter:blur(6px); }}
.smudge {{ position:absolute; background:#2b2f36; opacity:0.88; border-radius:6px; }}
.smudge.a {{ left:40px; top:310px; width:380px; height:46px; }}
.smudge.b {{ left:120px; top:380px; width:420px; height:60px; }}
</style></head><body class="{obscure.strip()}">
<div class="status"><span>10:42</span><span>5G &#9646;&#9646;&#9646; 87%</span></div>
<div class="header">{esc(scenario["sender"])}</div>
<div class="stamp">Today 09:15</div>
<div class="bubble">{lines}{small}</div>
{smudge}
<div class="keyboard"></div>
</body></html>
"""


def render_png(chrome: str, scenario: dict, destination: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(page_html(scenario), encoding="utf-8")
        shot = Path(tmp) / "shot.png"
        command = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--window-size={WIDTH},{HEIGHT}",
            f"--screenshot={shot}",
            f"--user-data-dir={Path(tmp) / 'profile'}",
            page.as_uri(),
        ]
        subprocess.run(command, check=True, capture_output=True, timeout=60)
        if not shot.exists():
            raise SystemExit(f"Chrome produced no screenshot for {scenario['id']}")
        with Image.open(shot) as raw:
            image = raw.convert("RGB")
        if image.size != (WIDTH, HEIGHT):
            image = image.crop((0, 0, WIDTH, HEIGHT))
        image.save(destination, format="PNG", optimize=True)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    chrome = find_chrome()
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    for scenario in SCENARIOS:
        sid = scenario["id"]
        png = IMAGES_DIR / f"{sid}.png"
        jpg = IMAGES_DIR / f"{sid}.q90.jpg"
        render_png(chrome, scenario, png)
        with Image.open(png) as image:
            image.convert("RGB").save(jpg, format="JPEG", quality=90)
        digests = [sha256(png), sha256(jpg)]
        fixture_id = f"image_{sid}"
        write_json(
            FIXTURES_DIR / f"{fixture_id}.json",
            {
                "id": fixture_id,
                "description": f"Screenshot fixture: {scenario['scenario']}.",
                "samples": [],
                "image_sha256": digests,
                "extraction": scenario["extraction"],
            },
        )
        # The API returns money as a decimal string with two places.
        expected = dict(scenario["expected"])
        if expected["requested_amount"]:
            expected["requested_amount"] = f"{Decimal(expected['requested_amount']):.2f}"
        expected["amounts"] = [[f"{Decimal(v):.2f}", role] for v, role in expected["amounts"]]
        manifest.append(
            {
                "id": sid,
                "fixture_id": fixture_id,
                "files": {"png": png.name, "jpeg_q90": jpg.name},
                "sha256": {"png": digests[0], "jpeg_q90": digests[1]},
                "language": scenario["language"],
                "scenario": scenario["scenario"],
                "dimensions": {"width": WIDTH, "height": HEIGHT},
                "expected": {
                    **expected,
                    "currency": "INR" if expected["amounts"] else None,
                    "requested_amount_grounding": (
                        "not_checkable" if expected["requested_amount"] else None
                    ),
                },
            }
        )
        print(f"wrote {png.name} and {jpg.name}")
    write_json(IMAGES_DIR / "manifest.json", {"images": manifest})
    print(f"wrote manifest.json ({len(manifest)} scenarios)", file=sys.stderr)


if __name__ == "__main__":
    main()
