"""Offline, reproducible evaluation of the local ML checks (Features 1–5).

Run from backend/:  uv run python scripts/evaluate_ml_models.py [--json out.json]

Synthetic data only. No network, no AI provider, no database. The numbers describe the
synthetic evaluation sets in tests/ai/ml_eval/ and are not real-world accuracy.

Sets:
- validation: dataset records with split="validation"; scored by a model trained on the
  "train" split only (template families never cross splits).
- held-out: tests/ai/ml_eval/scam_heldout.json; never used for training or tuning; scored by
  the production model (train + validation).
- regression: tests/ai/ml_eval/scam_regression.json; the failures found by the 6E.AI.1 audit.
  They were visible during the corrections, so they are reported separately.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from decimal import Decimal
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.ml.classifier import MANIPULATION_TECHNIQUES, SCAM_CATEGORIES  # noqa: E402
from app.ml.dataset import get_records  # noqa: E402
from app.ml.evaluation import (  # noqa: E402
    binary_counts,
    evidence_grounded,
    macro_f1,
    max_similarity,
    per_label_counts,
)

EVAL = BACKEND / "tests" / "ai" / "ml_eval"
LANGS = ("en", "hi", "hinglish")

CATEGORY_TO_PATTERN = {
    "fake_kyc_update": "fake_kyc_verification",
    "electricity_disconnection": "electricity_disconnection_scare",
    "fake_refund": "fake_refund_or_reward",
    "cashback_and_rewards": "fake_refund_or_reward",
    "fake_customer_support": "fake_customer_support",
    "government_impersonation": "government_legal_impersonation",
    "job_and_task_scam": "job_task_advance_fee",
    "investment_manipulation": "investment_high_returns",
    "fake_delivery_charges": "fake_parcel_delivery_fee",
    "emergency_money_request": "emergency_impersonation_request",
}


def load(name: str) -> list[dict]:
    return json.loads((EVAL / name).read_text("utf-8"))["records"]


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def score_scam_set(detect_fn, records: list[dict]) -> dict:
    rows = []
    for rec in records:
        result = detect_fn(rec["text"])
        rows.append(
            {
                "id": rec["id"],
                "language": rec["language"],
                "scam": rec["scam"],
                "flagged": result.risk_level != "NONE",
                "risk": result.risk_level,
                "categories": sorted(s.label for s in result.signals if s.kind == "scam_category"),
                "techniques": sorted(s.label for s in result.signals if s.kind == "manipulation"),
                "evidence": [e for s in result.signals for e in s.matched_evidence],
                "truth_categories": rec["scam_categories"],
                "truth_techniques": rec["manipulation_techniques"],
            }
        )
    report: dict = {"n": len(rows), "binary": {}}
    for lang in ("all", *LANGS):
        sel = [r for r in rows if lang == "all" or r["language"] == lang]
        if not sel:
            continue
        counts = binary_counts([r["scam"] for r in sel], [r["flagged"] for r in sel])
        report["binary"][lang] = {
            **counts.as_dict(),
            "legitimate_rated_high": sum((not r["scam"]) and r["risk"] == "HIGH" for r in sel),
            "scams": sum(r["scam"] for r in sel),
            "legitimate": sum(not r["scam"] for r in sel),
        }
    cat = per_label_counts(
        SCAM_CATEGORIES,
        [set(r["truth_categories"]) for r in rows],
        [set(r["categories"]) for r in rows],
    )
    tech = per_label_counts(
        MANIPULATION_TECHNIQUES,
        [set(r["truth_techniques"]) for r in rows],
        [set(r["techniques"]) for r in rows],
    )
    report["category_macro_f1"] = macro_f1(cat)
    report["technique_macro_f1"] = macro_f1(tech)
    report["per_category"] = {k: v.as_dict() for k, v in cat.items()}
    report["per_technique"] = {k: v.as_dict() for k, v in tech.items()}
    text_by_id = {r["id"]: r["text"] for r in records}
    total = sum(len(r["evidence"]) for r in rows)
    grounded = sum(evidence_grounded(e, text_by_id[r["id"]]) for r in rows for e in r["evidence"])
    report["evidence"] = {"items": total, "grounded": grounded}
    report["false_positives"] = [r["id"] for r in rows if r["flagged"] and not r["scam"]]
    report["false_negatives"] = [r["id"] for r in rows if r["scam"] and not r["flagged"]]
    report["rows"] = rows
    return report


def print_scam(title: str, rep: dict) -> None:
    print(f"\n== F1 {title} (n={rep['n']}) ==")
    for lang, b in rep["binary"].items():
        print(
            f"  {lang:9s} n={b['n']:3d} scams={b['scams']:3d} legit={b['legitimate']:3d} "
            f"tp={b['tp']} fp={b['fp']} fn={b['fn']} tn={b['tn']} "
            f"P={_fmt(b['precision'])} R={_fmt(b['recall'])} F1={_fmt(b['f1'])} "
            f"legit_HIGH={b['legitimate_rated_high']}"
        )
    print(
        f"  category macro-F1={_fmt(rep['category_macro_f1'])} "
        f"technique macro-F1={_fmt(rep['technique_macro_f1'])}"
    )
    ev = rep["evidence"]
    print(f"  evidence grounded: {ev['grounded']}/{ev['items']}")
    print(f"  false positives: {rep['false_positives']}")
    print(f"  false negatives: {rep['false_negatives']}")


def evaluate_f1(report: dict) -> None:
    from app.ml.classifier import train_classifier
    from app.ml.scam_detector import detect, detect_with

    records = get_records()
    splits = {r.get("split", "train") for r in records}
    train = [r for r in records if r.get("split", "train") == "train"]
    validation = [r for r in records if r.get("split") == "validation"]
    corpus = [r["text"] for r in records]
    report["dataset"] = {
        "records": len(records),
        "splits": {s: sum(r.get("split", "train") == s for r in records) for s in sorted(splits)},
        "languages": {lang: sum(r.get("language") == lang for r in records) for lang in LANGS},
        "legitimate": sum(
            not r["scam_categories"] and not r["manipulation_techniques"] for r in records
        ),
        "families": len({r.get("family", r["text"]) for r in records}),
    }
    print("== Dataset ==")
    print(f"  {report['dataset']}")

    if validation:
        t0 = time.perf_counter()
        train_only = train_classifier(train)
        report["train_only_fit_seconds"] = round(time.perf_counter() - t0, 3)
        val_records = [
            {
                "id": r.get("id", str(i)),
                "language": r.get("language", "en"),
                "scam": bool(r["scam_categories"] or r["manipulation_techniques"]),
                "scam_categories": r["scam_categories"],
                "manipulation_techniques": r["manipulation_techniques"],
                "text": r["text"],
            }
            for i, r in enumerate(validation)
        ]
        report["validation"] = score_scam_set(lambda t: detect_with(train_only, t), val_records)
        print_scam("validation (model trained on the train split only)", report["validation"])

    for name, key in (
        ("scam_heldout.json", "heldout"),
        ("scam_heldout_b.json", "heldout_b"),
        ("scam_regression.json", "regression"),
    ):
        recs = load(name)
        sims = [max_similarity(r["text"], corpus) for r in recs]
        rep = score_scam_set(detect, recs)
        rep["max_similarity_to_training"] = round(max(sims), 3)
        rep["mean_similarity_to_training"] = round(sum(sims) / len(sims), 3)
        report[key] = rep
        print_scam(f"{key} (production model)", rep)
        print(
            f"  similarity to training texts: max={rep['max_similarity_to_training']} "
            f"mean={rep['mean_similarity_to_training']}"
        )


def evaluate_f3(report: dict) -> None:
    from app.ml.semantic_matcher import load_pattern_library, match_semantic_patterns

    patterns, _ = load_pattern_library()
    heldout = load("scam_heldout.json")
    extra = load("semantic_heldout_extra.json")
    cases = []
    for r in heldout:
        expected = None
        if r["scam"] and r["scam_categories"]:
            expected = CATEGORY_TO_PATTERN[r["scam_categories"][0]]
        kind = "scam" if r["scam"] else "legit"
        if r["scam"] and not expected:
            kind = "scam_uncategorised"
        cases.append((r["id"], kind, r["language"], expected, r["text"]))
    cases += [(r["id"], "legit", r["language"], None, r["text"]) for r in extra]
    reg = [
        (r["id"], f"regression_{r['kind']}", r["language"], r["expected_pattern"], r["text"])
        for r in load("semantic_regression.json")
    ]
    lib = [
        (f"lib-{p.pattern_id}-{i}", "library_reference", "lib", p.pattern_id, ref)
        for p in patterns
        for i, ref in enumerate(p.references)
    ]
    cases_b = []
    for r in load("scam_heldout_b.json"):
        expected = CATEGORY_TO_PATTERN[r["scam_categories"][0]] if r["scam_categories"] else None
        kind = "scam" if expected else ("legit" if not r["scam"] else "scam_uncategorised")
        cases_b.append((r["id"], kind, r["language"], expected, r["text"]))
    out: dict = {}
    for set_name, items in (
        ("heldout", cases),
        ("heldout_b", cases_b),
        ("regression", reg),
        ("library", lib),
    ):
        rows = []
        for cid, kind, lang, expected, text in items:
            got = [m.pattern.pattern_id for m in match_semantic_patterns(text)]
            rows.append(
                {"id": cid, "kind": kind, "language": lang, "expected": expected, "got": got}
            )
        summary: dict = {}
        for kind in sorted({r["kind"] for r in rows}):
            sel = [r for r in rows if r["kind"] == kind]
            if any(r["expected"] for r in sel):
                exp = [r for r in sel if r["expected"]]
                summary[kind] = {
                    "n": len(exp),
                    "recall_at_1": sum(bool(r["got"]) and r["got"][0] == r["expected"] for r in exp)
                    / len(exp),
                    "recall_at_2": sum(r["expected"] in r["got"] for r in exp) / len(exp),
                    "no_match": sum(not r["got"] for r in exp),
                }
            else:
                summary[kind] = {
                    "n": len(sel),
                    "false_match_rate": sum(bool(r["got"]) for r in sel) / len(sel),
                    "false_matches": [r["id"] for r in sel if r["got"]],
                }
        for lang in LANGS:
            sel = [r for r in rows if r["language"] == lang and r["expected"]]
            if sel and set_name == "heldout":
                summary[f"scam_{lang}"] = {
                    "n": len(sel),
                    "recall_at_2": sum(r["expected"] in r["got"] for r in sel) / len(sel),
                }
            leg = [r for r in rows if r["language"] == lang and r["kind"] == "legit"]
            if leg and set_name == "heldout":
                summary[f"legit_{lang}"] = {
                    "n": len(leg),
                    "false_match_rate": sum(bool(r["got"]) for r in leg) / len(leg),
                }
        out[set_name] = {"summary": summary, "rows": rows}
        print(f"\n== F3 {set_name} ==")
        for k, v in summary.items():
            print(f"  {k:32s} {v}")
    report["f3"] = out


def evaluate_f4(report: dict) -> None:
    from app.ml.impersonation_detector import detect_recipient_impersonation

    cases = load("impersonation_cases.json")
    rows = []
    for c in cases:
        r = detect_recipient_impersonation(c["selected"], expected_recipient=c.get("expected"))
        rows.append(
            {
                **c,
                "got": r.concern_level,
                "reference": r.matched_reference,
                "ok": r.concern_level in c["acceptable"],
            }
        )
    report["f4"] = {"n": len(rows), "correct": sum(r["ok"] for r in rows), "rows": rows}
    print(f"\n== F4 impersonation: {sum(r['ok'] for r in rows)}/{len(rows)} as expected ==")
    for r in rows:
        if not r["ok"]:
            print(f"  UNEXPECTED {r['selected']!r} -> {r['got']} ({r['reference']})")


def evaluate_f5(report: dict) -> None:
    from app.ml.intent_direction import assess_intent_direction

    cases = load("intent_cases.json")
    rows = []
    for c in cases:
        r = assess_intent_direction(
            message_text=c["text"],
            extracted_financial_intent=c.get("extracted_financial_intent"),
            amount=Decimal("499.00"),
            simulated_action=c.get("simulated_action", "pay_debit"),
        )
        rows.append(
            {
                **c,
                "got_direction": r.expected_direction,
                "got_mismatch": r.intent_mismatch,
                "ok": r.expected_direction == c["expected_direction"]
                and r.intent_mismatch == c["expected_mismatch"],
            }
        )
    by_lang = {
        lang: f"{sum(r['ok'] for r in rows if r['language'] == lang)}/"
        f"{sum(r['language'] == lang for r in rows)}"
        for lang in LANGS
    }
    report["f5"] = {
        "n": len(rows),
        "correct": sum(r["ok"] for r in rows),
        "by_language": by_lang,
        "rows": rows,
    }
    print(f"\n== F5 intent: {sum(r['ok'] for r in rows)}/{len(rows)} as expected {by_lang} ==")
    for r in rows:
        if not r["ok"]:
            print(f"  UNEXPECTED {r['text'][:70]!r} -> {r['got_direction']} {r['got_mismatch']}")


def evaluate_f2(report: dict) -> None:
    from app.ml.anomaly_detector import detect_payment_anomaly
    from app.ml.personas import get_persona

    scenarios = [
        ("household_customer", "12000.00", "electricity", "mch_sunrise_power"),
        ("household_customer", "520.00", "electricity", "mch_sunrise_power"),
        ("household_customer", "1200.00", "electricity", "mch_sunrise_power"),
        ("household_customer", "2500.00", "broadband", None),
        ("salaried_professional", "45000.00", "education", None),
        ("senior_citizen", "0.01", None, None),
        ("new_customer", "500.00", None, None),
    ]
    rows = []
    for pid, amount, category, merchant in scenarios:
        t0 = time.perf_counter()
        r = detect_payment_anomaly(
            get_persona(pid), amount=Decimal(amount), category=category, merchant_id=merchant
        )
        rows.append(
            {
                "profile": pid,
                "amount": amount,
                "concern": r.concern_level,
                "method": r.method,
                "scope": r.baseline.scope,
                "median": str(r.baseline.median_amount),
                "mad": str(r.baseline.mad_amount),
                "ratio": str(r.baseline.ratio_to_median),
                "ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        )
    report["f2"] = rows
    print("\n== F2 anomaly scenarios ==")
    for r in rows:
        print(f"  {r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="also write the full report as JSON")
    parser.add_argument("--only", choices=["f1", "f2", "f3", "f4", "f5"], action="append")
    args = parser.parse_args()
    selected = set(args.only or ["f1", "f2", "f3", "f4", "f5"])
    report: dict = {}
    for key, fn in (
        ("f1", evaluate_f1),
        ("f3", evaluate_f3),
        ("f4", evaluate_f4),
        ("f5", evaluate_f5),
        ("f2", evaluate_f2),
    ):
        if key in selected:
            fn(report)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), "utf-8")


if __name__ == "__main__":
    main()
