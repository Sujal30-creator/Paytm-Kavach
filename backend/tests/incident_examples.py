"""Generates the Phase 3 example JSON under docs/examples/incidents from the real code.

Run ``uv run python -m tests.incident_examples`` from backend/ to rewrite the files. A test
(``tests/unit/test_incident_examples.py``) regenerates them in memory and compares, so an example
can never drift from the implemented schemas. All values are synthetic.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from app.schemas.incident import CreateIncidentRequest, Language
from app.services.incidents.facts import build_context
from app.services.incidents.plan import build_plan
from tests.draft_helpers import (
    EMPTY,
    incorrect_amount,
    mock_ai_draft,
    sensitive_shared,
    sparse,
    suspicious_unpaid,
    template_draft,
    unrecognised,
    wrong_recipient,
)
from tests.payment_repository_contract import make_assessment
from tests.repository_contract import make_record

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "docs" / "examples" / "incidents"


def _linked_context():
    analysis = make_record()
    return build_context(analysis, make_assessment(analysis.id))


def _create_request(facts, **extra: Any) -> dict[str, Any]:
    body = facts.model_dump(mode="json", exclude_none=True, exclude_defaults=False)
    body = {k: v for k, v in body.items() if v not in ([], None)}
    body["customer_confirmed"] = True
    body.update(extra)
    CreateIncidentRequest.model_validate(body)  # the example must be a valid request
    return body


def build_examples() -> dict[str, Any]:
    plan = lambda facts, lang="en", ctx=EMPTY: build_plan(facts, ctx, Language(lang))  # noqa: E731
    dump = lambda model: model.model_dump(mode="json")  # noqa: E731
    return {
        "plan_payment_not_made_en": dump(
            plan(
                suspicious_unpaid(reported_problems=[], sensitive_info_shared="no"),
                "en",
                _linked_context(),
            )
        ),
        "plan_suspicious_unpaid_en": dump(plan(suspicious_unpaid())),
        "plan_sensitive_information_hi": dump(plan(sensitive_shared(), "hi")),
        "plan_missing_information_en": dump(plan(sparse(payment_status="unknown"))),
        "create_request_incorrect_amount": _create_request(incorrect_amount()),
        "create_request_wrong_recipient": _create_request(
            wrong_recipient(primary_category="incorrect_recipient")
        ),
        "draft_incorrect_amount_template_en": dump(template_draft(incorrect_amount(), "en")),
        "draft_incorrect_amount_template_hi": dump(template_draft(incorrect_amount(), "hi")),
        "draft_incorrect_amount_mock_en": dump(asyncio.run(mock_ai_draft(incorrect_amount()))),
        "draft_wrong_recipient_template_en": dump(template_draft(wrong_recipient(), "en")),
        "draft_suspicious_unpaid_template_en": dump(template_draft(suspicious_unpaid(), "en")),
        "draft_unrecognised_template_en": dump(template_draft(unrecognised(), "en")),
        "draft_missing_information_template_en": dump(template_draft(sparse(), "en")),
    }


def render(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_all() -> None:
    EXAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    for name, value in build_examples().items():
        (EXAMPLES_DIR / f"{name}.json").write_text(render(value), encoding="utf-8")


if __name__ == "__main__":
    write_all()
    print(f"wrote {len(build_examples())} examples to {EXAMPLES_DIR}")
