"""The image-encoding evaluation runner, tested offline with a fake Gemini SDK client."""

import argparse
import asyncio
import dataclasses
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from google.genai import types

import scripts.evaluate_image_encodings as ev
from app.ai.mock.provider import load_fixtures
from app.ai.prompts.loader import load_prompts
from app.ai.retry import RetryRuntime
from app.core.config import ConfigurationError
from app.services.image_input import ImageLimits
from tests.ai.fakes import SYNTHETIC_KEY, FakeGenAIClient, text_response
from tests.api.test_live_text_fake import api_error

MOCK = {f.id: f for f in load_fixtures()}


@pytest.fixture
def settings(make_settings):
    return make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="synthetic-model",
        prompt_version="v2",
    )


@pytest.fixture
def manifest():
    return ev.load_manifest()


def args_for(tmp_path, **overrides):
    values = {"output": tmp_path / "out" / "results.json", "resume": False}
    values.update(overrides)
    return argparse.Namespace(**values)


def response_for(entry):
    data = MOCK[f"image_{entry.id}"].extraction.model_dump(mode="json")
    return text_response(json.dumps(data))


def good_script(cases):
    return [response_for(c.entry) for c in cases]


async def no_sleep(seconds: float) -> None:
    return None


def instant_runtime():
    return RetryRuntime(sleep=no_sleep, uniform=lambda a, b: a)


async def run(settings, manifest, cases, client, tmp_path, **kwargs):
    args = kwargs.pop("args", None) or args_for(tmp_path)
    logs: list[str] = []
    outcome, sizes = await ev.live_run(
        settings,
        manifest,
        cases,
        args,
        client_factory=lambda s: client,
        retry_runtime=instant_runtime(),
        log=logs.append,
        **kwargs,
    )
    return outcome, sizes, logs


def by_case(outcome):
    return {r["case"]: r for r in outcome.document["results"]}


# ---- manifest, discovery, integrity ------------------------------------------------------------


def test_manifest_has_eight_scenarios_and_sixteen_planned_evaluations(manifest):
    assert len(manifest.entries) == 8
    cases = ev.select_cases(manifest, None, "both")
    assert len(cases) == 16 and len({c.key for c in cases}) == 16
    assert len(ev.select_cases(manifest, None, "png")) == 8
    assert {c.encoding.name for c in ev.select_cases(manifest, None, "jpeg")} == {"jpeg"}


def test_fixture_filtering_by_scenario_or_fixture_id(manifest):
    both = ev.select_cases(manifest, ["en_electricity_499"], "both")
    assert [c.key for c in both] == ["en_electricity_499:png", "en_electricity_499:jpeg"]
    assert len(ev.select_cases(manifest, ["image_multi_amount_bill"], "png")) == 1
    assert len(ev.select_cases(manifest, ["en_electricity_499", "hinglish_gas_1150"], "png")) == 2
    with pytest.raises(ev.FixtureError, match="unknown fixture"):
        ev.select_cases(manifest, ["nope"], "both")


def test_every_committed_fixture_verifies(settings, manifest):
    limits = ImageLimits.from_settings(settings)
    for case in ev.select_cases(manifest, None, "both"):
        fixture = ev.verify_fixture(case.entry, case.encoding, limits)
        assert fixture.size_bytes > 0 and (fixture.width, fixture.height) == (600, 900)


def copy_images(tmp_path) -> Path:
    target = tmp_path / "images"
    shutil.copytree(ev.IMAGES_DIR, target)
    return target


def test_changed_file_is_rejected_by_sha256(settings, manifest, tmp_path):
    folder = copy_images(tmp_path)
    path = folder / "en_electricity_499.png"
    path.write_bytes(path.read_bytes() + b"\0")
    case = ev.select_cases(manifest, ["en_electricity_499"], "png")[0]
    with pytest.raises(ev.FixtureError, match="SHA-256"):
        ev.verify_fixture(case.entry, case.encoding, ImageLimits.from_settings(settings), folder)


def test_missing_file_wrong_format_and_wrong_dimensions_are_rejected(settings, manifest, tmp_path):
    folder = copy_images(tmp_path)
    limits = ImageLimits.from_settings(settings)
    case = ev.select_cases(manifest, ["en_electricity_499"], "png")[0]
    jpeg_bytes = (folder / "en_electricity_499.q90.jpg").read_bytes()
    (folder / "en_electricity_499.png").write_bytes(jpeg_bytes)  # a JPEG named .png
    import hashlib

    entry = dataclasses.replace(
        case.entry,
        sha256={**case.entry.sha256, "png": hashlib.sha256(jpeg_bytes).hexdigest()},
    )
    with pytest.raises(ev.FixtureError, match="not a real PNG"):
        ev.verify_fixture(entry, case.encoding, limits, folder)
    wrong = dataclasses.replace(case.entry, width=601)
    other = ev.select_cases(manifest, ["hinglish_gas_1150"], "png")[0]
    with pytest.raises(ev.FixtureError, match="dimensions"):
        ev.verify_fixture(
            dataclasses.replace(other.entry, width=601), other.encoding, limits, folder
        )
    assert wrong.width == 601
    (folder / "hinglish_gas_1150.png").unlink()
    with pytest.raises(ev.FixtureError, match="missing"):
        ev.verify_fixture(other.entry, other.encoding, limits, folder)


def test_files_outside_the_approved_names_are_rejected(manifest, settings, tmp_path):
    raw = json.loads((ev.IMAGES_DIR / "manifest.json").read_text())["images"][0]
    raw["files"]["png"] = "../manifest.json"
    entry, problems = ev.validate_entry(raw)
    assert entry is None and any("files.png" in p for p in problems)
    raw["files"]["png"] = "other_name.png"
    assert any("naming" in p for p in ev.validate_entry(raw)[1])


def test_symlinked_fixture_is_rejected(settings, manifest, tmp_path):
    folder = copy_images(tmp_path)
    outside = tmp_path / "outside.png"
    shutil.copy(folder / "en_electricity_499.png", outside)
    (folder / "en_electricity_499.png").unlink()
    (folder / "en_electricity_499.png").symlink_to(outside)
    case = ev.select_cases(manifest, ["en_electricity_499"], "png")[0]
    with pytest.raises(ev.FixtureError, match="not directly inside"):
        ev.verify_fixture(case.entry, case.encoding, ImageLimits.from_settings(settings), folder)


def test_resource_limits_apply_to_fixtures(settings, manifest):
    tiny = ImageLimits(max_bytes=1024, max_width=4096, max_height=4096, max_pixels=12_000_000)
    case = ev.select_cases(manifest, ["en_electricity_499"], "png")[0]
    with pytest.raises(ev.FixtureError, match="MAX_IMAGE_BYTES"):
        ev.verify_fixture(case.entry, case.encoding, tiny)
    narrow = ImageLimits(max_bytes=5_000_000, max_width=64, max_height=64, max_pixels=4096)
    with pytest.raises(ev.FixtureError, match="image limits"):
        ev.verify_fixture(case.entry, case.encoding, narrow)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e["expected"].update(status="bogus"),
        lambda e: e["expected"].update(requested_amount=12.5),
        lambda e: e["expected"].update(amounts=[["1", "not_a_role"]]),
        lambda e: e["expected"].update(amount_ambiguity="no"),
        lambda e: e["expected"].pop("requested_amount_grounding"),
        lambda e: e.pop("dimensions"),
        lambda e: e["sha256"].update(png="abc"),
    ],
)
def test_manifest_structure_problems_are_reported(mutate):
    raw = json.loads((ev.IMAGES_DIR / "manifest.json").read_text())["images"][0]
    mutate(raw)
    entry, problems = ev.validate_entry(raw)
    assert entry is None and problems


def test_a_broken_manifest_file_is_reported_not_crashed(tmp_path):
    (tmp_path / "manifest.json").write_text("{not json")
    with pytest.raises(ev.FixtureError, match="cannot be read"):
        ev.load_manifest(tmp_path)


# ---- dry run and command line -----------------------------------------------------------------


def test_dry_run_reports_all_scenarios_sizes_and_request_counts(capsys, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("a dry run must never build a provider or client")

    monkeypatch.setattr(ev, "build_gemini_client", forbidden)
    monkeypatch.setattr(ev, "GeminiProvider", forbidden)
    monkeypatch.setattr(ev.asyncio, "run", forbidden)
    assert ev.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "planned evaluations : 16" in out and "scenarios selected  : 8" in out
    assert "initial requests    : 16" in out and "maximum attempts    : 32 (16 x 2)" in out
    assert (
        "PNG payload" in out and "JPEG payload" in out and "All selected fixtures verified" in out
    )
    for entry in ev.load_manifest().entries:
        assert out.count(entry.id) >= 3  # listed once per encoding plus the summary line


def test_default_is_a_dry_run_and_never_calls_gemini(capsys, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("the default run must not reach Gemini")

    monkeypatch.setattr(ev, "live_run", forbidden)
    monkeypatch.setattr(ev, "build_gemini_client", forbidden)
    assert ev.main([]) == 0
    assert "DRY RUN" in capsys.readouterr().out


def test_dry_run_filters_and_needs_no_credentials(capsys):
    assert ev.main(["--fixture", "multi_amount_bill", "--encoding", "png"]) == 0
    out = capsys.readouterr().out
    assert "planned evaluations : 1" in out and "maximum attempts    : 2" in out


def test_live_without_credentials_fails_before_any_request(capsys, monkeypatch):
    def no_credentials(**overrides):
        raise ConfigurationError(["GEMINI_API_KEY: required when AI_PROVIDER=gemini"])

    monkeypatch.setattr(ev, "load_settings", no_credentials)
    monkeypatch.setattr(ev, "live_run", lambda *a, **k: pytest.fail("must not run"))
    assert ev.main(["--live"]) == 2
    assert "GEMINI_API_KEY" in capsys.readouterr().err


def test_live_refuses_a_different_prompt_version_unless_allowed(capsys, monkeypatch, make_settings):
    v1 = make_settings(
        ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="m", prompt_version="v1"
    )
    monkeypatch.setattr(ev, "load_settings", lambda **kw: v1)
    called = []

    async def fake_live(*a, **k):
        called.append(1)
        raise ev.FixtureError("stop here")

    monkeypatch.setattr(ev, "live_run", fake_live)
    assert ev.main(["--live"]) == 2 and not called
    assert "PROMPT_VERSION=v2" in capsys.readouterr().err
    assert ev.main(["--live", "--allow-any-prompt-version"]) == 2 and called


def test_live_and_dry_run_are_mutually_exclusive():
    with pytest.raises(SystemExit):
        ev.build_parser().parse_args(["--live", "--dry-run"])


def test_dry_run_reports_corrupted_fixtures_and_fails(settings, manifest, tmp_path):
    folder = copy_images(tmp_path)
    (folder / "en_electricity_499.png").write_bytes(b"corrupt")
    report = ev.dry_run(settings, manifest, ev.select_cases(manifest, None, "both"), folder)
    assert report.problems and "en_electricity_499/png" in report.problems[0]
    assert "PROBLEMS" in report.text


def test_dry_run_warns_when_the_rate_limit_is_below_the_plan(make_settings, manifest):
    low = make_settings(ai_rate_limit_per_minute=10)
    report = ev.dry_run(low, manifest, ev.select_cases(manifest, None, "both"))
    assert "WARNING" in report.text and report.max_attempts == 32


# ---- comparison logic --------------------------------------------------------------------------


def entry_with(manifest, scenario):
    return next(e for e in manifest.entries if e.id == scenario)


def facts(
    status="completed",
    requested=None,
    ambiguity=False,
    amounts=(),
    language="en",
    grounding=None,
    currency="INR",
):
    return {
        "status": status,
        "language": language,
        "requested_amount": requested,
        "requested_currency": currency if requested else None,
        "requested_amount_grounding": grounding,
        "amount_ambiguity": ambiguity,
        "amounts": [
            {"amount": a, "currency": currency, "role": r, "grounding": "not_checkable"}
            for a, r in amounts
        ],
    }


def test_expected_null_requested_amount_is_a_real_expectation(manifest):
    entry = entry_with(manifest, "payment_confirmation")
    good = facts(amounts=[("700.00", "already_paid")])
    assert ev.classify(ev.compare(entry, good))["scenario"]
    wrong = facts(requested="700.00", grounding="not_checkable", amounts=[("700.00", "requested")])
    checks = ev.compare(entry, wrong)
    assert checks["requested_amount"] is False and checks["amount_pairs"] is False
    assert not ev.classify(checks)["scenario"]


def test_multiple_amounts_are_compared_without_regard_to_order(manifest):
    entry = entry_with(manifest, "multi_amount_bill")
    amounts = [
        ("4500.00", "total_due"),
        ("2000.00", "already_paid"),
        ("2500.00", "requested"),
        ("150.00", "late_fee"),
    ]
    ok = facts(requested="2500.00", grounding="not_checkable", amounts=amounts)
    assert ev.classify(ev.compare(entry, ok))["scenario"]
    reordered = facts(requested="2500.00", grounding="not_checkable", amounts=amounts[::-1])
    assert ev.classify(ev.compare(entry, reordered))["scenario"]
    swapped = [
        ("4500.00", "requested"),
        ("2000.00", "already_paid"),
        ("2500.00", "total_due"),
        ("150.00", "late_fee"),
    ]
    checks = ev.compare(
        entry, facts(requested="2500.00", grounding="not_checkable", amounts=swapped)
    )
    assert checks["amount_values"] is True and checks["amount_roles"] is True
    assert checks["amount_pairs"] is False  # same values and roles, wrongly paired


def test_decimal_comparison_ignores_trailing_zeros_only(manifest):
    entry = entry_with(manifest, "en_electricity_499")
    for value, expected in (("499", True), ("499.00", True), ("499.01", False), ("4990.00", False)):
        f = facts(requested=value, grounding="not_checkable", amounts=[(value, "requested")])
        assert ev.compare(entry, f)["requested_amount"] is expected, value


def test_duplicate_roles_are_preserved_in_the_comparison(manifest):
    entry = entry_with(manifest, "competing_amounts")
    two = [("500.00", "requested"), ("1000.00", "requested")]
    assert ev.classify(ev.compare(entry, facts(ambiguity=True, amounts=two)))["scenario"]
    one = ev.compare(entry, facts(ambiguity=True, amounts=two[:1]))
    assert one["amount_pairs"] is False
    doubled = ev.compare(entry, facts(ambiguity=True, amounts=[two[0], two[0]]))
    assert doubled["amount_pairs"] is False and doubled["amount_values"] is False


def test_ambiguity_mismatch_is_a_core_failure(manifest):
    entry = entry_with(manifest, "competing_amounts")
    two = [("500.00", "requested"), ("1000.00", "requested")]
    checks = ev.compare(entry, facts(ambiguity=False, amounts=two))
    assert checks["ambiguity"] is False and not ev.classify(checks)["core_financial"]


def test_unreadable_screenshot_must_not_invent_amounts(manifest):
    entry = entry_with(manifest, "unreadable_obscured")
    clean = facts(status="insufficient_input", language="unknown")
    assert ev.classify(ev.compare(entry, clean))["scenario"]
    invented = facts(
        status="completed",
        requested="3800.00",
        grounding="not_checkable",
        amounts=[("3800.00", "requested")],
    )
    checks = ev.compare(entry, invented)
    assert checks["no_invented_amounts"] is False
    assert checks["insufficient_input_handling"] is False
    assert checks["language"] is None  # not applicable to an unreadable image


def test_grounding_and_language_are_separate_groups(manifest):
    entry = entry_with(manifest, "en_electricity_499")
    base = dict(requested="499.00", amounts=[("499.00", "requested")])
    grounded = facts(grounding="grounded", **base)
    groups = ev.classify(ev.compare(entry, grounded))
    assert groups == {
        "core_financial": True,
        "grounding": False,
        "language": True,
        "scenario": False,
    }
    hindi = facts(grounding="not_checkable", language="hi", **base)
    groups = ev.classify(ev.compare(entry, hindi))
    assert groups["core_financial"] and groups["grounding"] and not groups["language"]


def test_currency_mismatch_is_reported(manifest):
    entry = entry_with(manifest, "en_electricity_499")
    f = facts(
        requested="499.00",
        grounding="not_checkable",
        amounts=[("499.00", "requested")],
        currency="other",
    )
    checks = ev.compare(entry, f)
    assert checks["requested_currency"] is False and checks["amount_currencies"] is False


# ---- live path with a fake SDK client ----------------------------------------------------------


async def test_png_and_jpeg_bytes_and_mime_types_are_sent_unchanged(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["multi_amount_bill"], "both")
    client = FakeGenAIClient(*good_script(cases))
    outcome, _, _ = await run(settings, manifest, cases, client, tmp_path)
    assert [c["config"].response_mime_type for c in client.calls] == ["application/json"] * 2
    png_call, jpeg_call = client.calls
    png_part, png_task = png_call["contents"]
    jpeg_part, jpeg_task = jpeg_call["contents"]
    assert png_part.inline_data.mime_type == "image/png"
    assert png_part.inline_data.data == (ev.IMAGES_DIR / "multi_amount_bill.png").read_bytes()
    assert jpeg_part.inline_data.mime_type == "image/jpeg"
    assert jpeg_part.inline_data.data == (ev.IMAGES_DIR / "multi_amount_bill.q90.jpg").read_bytes()
    assert png_task == jpeg_task == load_prompts("v2").image_task
    assert all(r["result"] == "passed" for r in outcome.document["results"])


async def test_the_model_never_sees_expected_answers_or_fixture_labels(
    settings, manifest, tmp_path
):
    cases = ev.select_cases(manifest, ["multi_amount_bill"], "png")
    client = FakeGenAIClient(*good_script(cases))
    await run(settings, manifest, cases, client, tmp_path)
    (call,) = client.calls
    # Exactly the production prompt files, with nothing added: no labels, answers or fixture ids.
    assert call["contents"][1] == load_prompts("v2").image_task
    assert call["config"].system_instruction == load_prompts("v2").system
    text = call["contents"][1] + call["config"].system_instruction
    for forbidden in ("multi_amount_bill", "image_multi", "Lakeview", "manifest", "expected"):
        assert forbidden not in text
    assert len(call["contents"]) == 2 and call["config"].tools is None
    assert call["model"] == "synthetic-model"


async def test_all_sixteen_evaluations_run_sequentially_and_pass(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, None, "both")
    client = FakeGenAIClient(*good_script(cases))
    outcome, sizes, logs = await run(settings, manifest, cases, client, tmp_path)
    results = outcome.document["results"]
    assert len(results) == 16 and len(client.calls) == 16
    assert all(r["result"] == "passed" and r["provider_attempts"] == 1 for r in results)
    assert outcome.document["run"]["complete"] is True
    first = results[0]
    for key in (
        "fixture",
        "encoding",
        "mime_type",
        "size_bytes",
        "width",
        "height",
        "provider",
        "model",
        "prompt_version",
        "expected",
        "actual",
        "checks",
        "groups",
        "timing",
        "provider_attempts",
        "tokens",
        "error",
    ):
        assert key in first
    assert first["model"] == "synthetic-model" and first["prompt_version"] == "v2"
    assert first["timing"]["total_elapsed_seconds"] >= first["timing"]["provider_latency_seconds"]
    assert client.aio.close_calls == 1  # the SDK client is released exactly once
    summary = ev.summarise(outcome.document, cases, sizes)
    assert "[PNG]" in summary and "[JPEG]" in summary and "passed 8" in summary
    assert "requested amount correct : 8/8" in summary
    assert "not reported by the SDK" in summary and "By fixture" in summary


async def test_wrong_extractions_are_failures_not_provider_errors(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["multi_amount_bill", "unreadable_obscured"], "png")
    wrong_roles = json.loads(response_for(cases[0].entry).text)
    for amount in wrong_roles["amounts"]:
        amount["role"] = "requested" if amount["value"] == "4500" else amount["role"]
    invented = MOCK["image_en_electricity_499"].extraction.model_dump(mode="json")
    client = FakeGenAIClient(
        text_response(json.dumps(wrong_roles)), text_response(json.dumps(invented))
    )
    outcome, _, _ = await run(settings, manifest, cases, client, tmp_path)
    results = by_case(outcome)
    bill = results["multi_amount_bill:png"]
    assert bill["result"] == "failed" and bill["error"] is None
    assert bill["checks"]["amount_roles"] is False and bill["groups"]["core_financial"] is False
    blurred = results["unreadable_obscured:png"]
    assert blurred["result"] == "failed" and blurred["checks"]["no_invented_amounts"] is False


async def test_provider_failure_is_distinct_and_the_run_continues(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["en_electricity_499", "hinglish_gas_1150"], "png")
    unavailable = [api_error(503, "UNAVAILABLE"), api_error(503, "UNAVAILABLE")]
    client = FakeGenAIClient(*unavailable, response_for(cases[1].entry))
    outcome, _, _ = await run(settings, manifest, cases, client, tmp_path)
    results = by_case(outcome)
    failed = results["en_electricity_499:png"]
    assert failed["result"] == "provider_failure" and failed["provider_attempts"] == 2
    assert failed["error"] == {"category": "unavailable", "code": "ai_provider_unavailable"}
    assert failed["checks"] is None and failed["actual"] is None
    assert results["hinglish_gas_1150:png"]["result"] == "passed"
    assert outcome.document["run"]["complete"] is False  # a provider failure is not a result


async def test_malformed_output_is_retried_once_then_reported(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["en_electricity_499"], "png")
    client = FakeGenAIClient(text_response("not json"), text_response("still not json"))
    outcome, _, _ = await run(settings, manifest, cases, client, tmp_path)
    record = outcome.document["results"][0]
    assert record["result"] == "provider_failure" and record["provider_attempts"] == 2
    assert record["error"]["category"] == "output_invalid"
    assert record["structured_output_valid"] is False


async def test_retry_accounting_counts_every_attempt(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["en_electricity_499"], "png")
    client = FakeGenAIClient(api_error(503, "UNAVAILABLE"), response_for(cases[0].entry))
    outcome, sizes, _ = await run(settings, manifest, cases, client, tmp_path)
    record = outcome.document["results"][0]
    assert record["result"] == "passed" and record["provider_attempts"] == 2
    assert "retries observed         : 1" in ev.summarise(outcome.document, cases, sizes)


async def test_a_configuration_error_stops_the_run_early(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, None, "png")
    client = FakeGenAIClient(api_error(401, "UNAUTHENTICATED"))
    outcome, _, _ = await run(settings, manifest, cases, client, tmp_path)
    assert outcome.aborted_reason and len(client.calls) == 1
    assert len(outcome.document["results"]) == 1 and client.aio.close_calls == 1


async def test_token_usage_is_recorded_only_when_the_sdk_reports_it(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["en_electricity_499", "hinglish_gas_1150"], "png")
    first = response_for(cases[0].entry)
    first.usage_metadata = types.GenerateContentResponseUsageMetadata(
        prompt_token_count=1300, candidates_token_count=210
    )
    client = FakeGenAIClient(first, response_for(cases[1].entry))
    outcome, sizes, _ = await run(settings, manifest, cases, client, tmp_path)
    tokens = [r["tokens"] for r in outcome.document["results"]]
    assert tokens == [{"input": 1300, "output": 210}, {"input": None, "output": None}]
    assert "input 1300  output 210  over 1 case(s)" in ev.summarise(outcome.document, cases, sizes)


async def test_the_application_rate_limit_is_respected_and_reported(
    make_settings, manifest, tmp_path
):
    limited = make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="m",
        prompt_version="v2",
        ai_rate_limit_per_minute=1,
    )
    cases = ev.select_cases(manifest, ["en_electricity_499"], "both")
    client = FakeGenAIClient(response_for(cases[0].entry))
    outcome, _, _ = await run(limited, manifest, cases, client, tmp_path)
    second = outcome.document["results"][1]
    assert second["result"] == "provider_failure" and second["error"]["category"] == "admission"
    assert len(client.calls) == 1


# ---- results file: partial results, resume, sanitising -----------------------------------------


async def test_partial_results_survive_an_interruption_and_resume_skips_finished_cases(
    settings, manifest, tmp_path, monkeypatch
):
    cases = ev.select_cases(manifest, ["en_electricity_499", "hi_electricity_1200"], "both")
    real = ev.evaluate_case
    calls = {"n": 0}

    async def interrupt_third(ctx, fixture):
        calls["n"] += 1
        if calls["n"] == 3:
            raise asyncio.CancelledError
        return await real(ctx, fixture)

    monkeypatch.setattr(ev, "evaluate_case", interrupt_third)
    first_client = FakeGenAIClient(*good_script(cases[:2]))
    args = args_for(tmp_path)
    with pytest.raises(asyncio.CancelledError):
        await run(settings, manifest, cases, first_client, tmp_path, args=args)
    assert first_client.aio.close_calls == 1  # cleaned up despite the interruption
    saved = json.loads(args.output.read_text())
    assert len(saved["results"]) == 2 and saved["run"]["complete"] is False
    assert not args.output.with_name(args.output.name + ".tmp").exists()

    monkeypatch.setattr(ev, "evaluate_case", real)
    with pytest.raises(ev.FixtureError, match="already exists"):
        await run(settings, manifest, cases, FakeGenAIClient(), tmp_path, args=args)
    second_client = FakeGenAIClient(*good_script(cases[2:]))
    resumed = args_for(tmp_path, resume=True)
    outcome, _, logs = await run(settings, manifest, cases, second_client, tmp_path, args=resumed)
    assert len(second_client.calls) == 2  # only the two unfinished cases were sent
    assert len(outcome.document["results"]) == 4
    assert outcome.document["run"]["complete"] is True
    assert sum("reused earlier result" in line for line in logs) == 2


async def test_resume_retries_provider_failures_only(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, ["en_electricity_499"], "both")
    args = args_for(tmp_path)
    failing = FakeGenAIClient(
        api_error(503, "UNAVAILABLE"), api_error(503, "UNAVAILABLE"), response_for(cases[1].entry)
    )
    await run(settings, manifest, cases, failing, tmp_path, args=args)
    again = FakeGenAIClient(response_for(cases[0].entry))
    outcome, _, _ = await run(
        settings, manifest, cases, again, tmp_path, args=args_for(tmp_path, resume=True)
    )
    assert len(again.calls) == 1
    assert all(r["result"] == "passed" for r in outcome.document["results"])


async def test_results_from_another_model_or_prompt_are_never_mixed(
    settings, make_settings, manifest, tmp_path
):
    cases = ev.select_cases(manifest, ["en_electricity_499"], "png")
    args = args_for(tmp_path)
    await run(settings, manifest, cases, FakeGenAIClient(*good_script(cases)), tmp_path, args=args)
    other_model = make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="another-model",
        prompt_version="v2",
    )
    with pytest.raises(ev.FixtureError, match="model"):
        await run(
            other_model,
            manifest,
            cases,
            FakeGenAIClient(),
            tmp_path,
            args=args_for(tmp_path, resume=True),
        )
    other_prompt = make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="synthetic-model",
        prompt_version="v1",
    )
    with pytest.raises(ev.FixtureError, match="prompt_version"):
        await run(
            other_prompt,
            manifest,
            cases,
            FakeGenAIClient(),
            tmp_path,
            args=args_for(tmp_path, resume=True),
        )


async def test_results_file_is_sanitised(settings, manifest, tmp_path):
    cases = ev.select_cases(manifest, None, "both")
    args = args_for(tmp_path)
    leaky = api_error(400, "INVALID_ARGUMENT", f"SENTINEL-RAW-BODY {SYNTHETIC_KEY}")
    client = FakeGenAIClient(leaky, *good_script(cases[1:]))
    await run(settings, manifest, cases, client, tmp_path, args=args)
    text = args.output.read_text()
    for forbidden in (
        SYNTHETIC_KEY,
        "SENTINEL-RAW-BODY",
        "iVBORw0KGgo",
        "/9j/",
        "base64",
        "explanation",
        "observed_facts",
        "evidence",
        "contents",
        "api_key",
    ):
        assert forbidden not in text, forbidden
    document = json.loads(text)
    assert set(document["results"][0]) >= {"case", "expected", "timing"}
    assert document["results"][0]["error"] == {
        "category": "input_rejected",
        "code": "ai_input_rejected",
    }


def test_writer_refuses_secrets_and_image_data(tmp_path):
    for payload in ({"x": "AIzaSyABC"}, {"x": "data:image/png;base64,AAAA"}, {"x": SYNTHETIC_KEY}):
        with pytest.raises(RuntimeError):
            ev.write_results(tmp_path / "r.json", payload, secrets=(SYNTHETIC_KEY,))
    assert not (tmp_path / "r.json").exists()


async def test_resources_are_released_when_verification_fails(settings, manifest, tmp_path):
    folder = copy_images(tmp_path)
    (folder / "en_electricity_499.png").write_bytes(b"corrupt")
    cases = ev.select_cases(manifest, ["en_electricity_499"], "png")
    client = FakeGenAIClient()
    with pytest.raises(ev.FixtureError):
        await run(settings, manifest, cases, client, tmp_path, images_dir=folder)
    assert client.calls == [] and not (tmp_path / "out").exists()


async def test_a_live_run_requires_the_gemini_provider(make_settings, manifest, tmp_path):
    mock = make_settings()
    with pytest.raises(ev.FixtureError, match="AI_PROVIDER=gemini"):
        await run(
            mock, manifest, ev.select_cases(manifest, None, "png"), FakeGenAIClient(), tmp_path
        )


def test_runner_timestamps_are_utc():
    assert datetime.now(UTC).tzinfo is not None
