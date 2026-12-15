"""Generates the Phase 3 example JSON under docs/examples/incidents from the real code.

Run ``uv run python -m tests.incident_examples`` from backend/ to rewrite the files. A test
(``tests/unit/test_incident_examples.py``) regenerates them in memory and compares, so an example
can never drift from the implemented schemas. All values are synthetic.
"""

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.main import create_app
from app.schemas.incident import CreateIncidentRequest, Language
from app.services.incidents.facts import build_context
from app.services.incidents.plan import build_plan
from tests.conftest import SESSION_A, make_client, session_headers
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
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    PLAN,
    TEMPLATE,
    Clock,
    analysis_and_assessment,
    create_body,
    draft_url,
    facts_body,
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


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_REFERENCE = re.compile(r"KVC-DEMO-[A-Z2-7]{8}")
_REFERENCES = ["KVC-DEMO-ABCDEFGH", "KVC-DEMO-JKLMNPQR"]


def _stable(value: Any) -> Any:
    """Replace random identifiers and the request id with fixed, valid-looking examples."""
    ids: dict[str, str] = {}
    refs: dict[str, str] = {}
    text = json.dumps(value, ensure_ascii=False)
    text = _UUID.sub(
        lambda m: ids.setdefault(m.group(), f"00000000-0000-4000-8000-{len(ids) + 1:012d}"), text
    )
    text = _REFERENCE.sub(
        lambda m: refs.setdefault(m.group(), _REFERENCES[min(len(refs), 1)]), text
    )
    return json.loads(text)


async def _api_examples() -> dict[str, Any]:
    clock = Clock()
    settings = Settings(_env_file=None, ai_provider="mock", persistence_mode="memory")
    app = create_app(settings, clock=clock)
    headers = session_headers(SESSION_A)
    out: dict[str, Any] = {}

    def keep(name: str, response, request: Any = None) -> Any:
        body = response.json()
        if isinstance(body.get("meta"), dict) and "request_id" in body["meta"]:
            body["meta"]["request_id"] = "0123456789abcdef"
        out[name] = _stable(body)
        if request is not None:
            out[f"request_{name}"] = _stable(request)
        return body

    async with make_client(app) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c, headers)
        clock.advance(minutes=30)
        unpaid = {
            "analysis_id": analysis_id,
            "assessment_id": assessment_id,
            "payment_status": "not_made",
            "sensitive_info_shared": "no",
            "language": "en",
        }
        keep("plan_unpaid_linked", await c.post(PLAN, json=unpaid, headers=headers), unpaid)
        linked_body = create_body(
            analysis_id=analysis_id,
            assessment_id=assessment_id,
            payment_status="not_made",
            reported_amount=None,
            intended_amount=None,
            reported_problems=["suspicious_request"],
            primary_category="suspicious_payment_request",
            incident_date=None,
            payment_method=None,
        )
        keep(
            "incident_create_linked",
            await c.post(INCIDENTS, json=linked_body, headers=headers),
            linked_body,
        )
        standalone = create_body()
        created = keep(
            "incident_create_standalone",
            await c.post(INCIDENTS, json=standalone, headers=headers),
            standalone,
        )
        iid = created["incident_id"]
        url = f"{INCIDENTS}/{iid}"
        clock.advance(minutes=1)
        keep(
            "incident_draft_template",
            await c.post(draft_url(iid), json=TEMPLATE, headers=headers),
            TEMPLATE,
        )
        clock.advance(minutes=1)
        keep("incident_draft_ai", await c.post(draft_url(iid), json=AI, headers=headers), AI)
        hindi = {**AI, "language": "hi"}
        clock.advance(minutes=1)
        keep(
            "incident_draft_ai_hindi",
            await c.post(draft_url(iid), json=hindi, headers=headers),
            hindi,
        )
        clock.advance(minutes=1)
        update = {
            "action": "update_facts",
            "customer_confirmed": True,
            "facts": facts_body(reported_amount="5999.00"),
        }
        keep(
            "incident_update_facts_stale", await c.patch(url, json=update, headers=headers), update
        )
        clock.advance(minutes=1)
        keep(
            "incident_draft_regenerated",
            await c.post(draft_url(iid), json=TEMPLATE, headers=headers),
        )
        clock.advance(minutes=1)
        reviewed = {"action": "mark_reviewed"}
        keep("incident_mark_reviewed", await c.patch(url, json=reviewed, headers=headers), reviewed)
        clock.advance(minutes=1)
        closing = {"action": "close"}
        keep("incident_close", await c.patch(url, json=closing, headers=headers), closing)
        reported = {"action": "report_external_submission", "channel": "bank"}
        other = (await c.post(INCIDENTS, json=standalone, headers=headers)).json()["incident_id"]
        clock.advance(minutes=1)
        keep(
            "incident_report_external_submission",
            await c.patch(f"{INCIDENTS}/{other}", json=reported, headers=headers),
            reported,
        )
    return out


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
        **asyncio.run(_api_examples()),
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
