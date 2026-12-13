import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jinja2")
pytest.importorskip("multipart")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from medplain import web
from medplain.check import FaithfulnessReport
from medplain.translate_te import TranslationResult


def test_unverified_numbers_are_highlighted_safely() -> None:
    report = FaithfulnessReport(
        unverified_tokens=("777 mg",),
        segment_count=0,
        used_segment_ids=(),
        unused_segments=(),
        unused_safety_segments=(),
    )

    highlighted = web._highlight_unverified_numbers(
        "Dose 777 mg <script>alert(1)</script>",
        report,
    )

    assert "<mark class=\"unverified\">777</mark>" in highlighted
    assert "&lt;script&gt;" in highlighted
    assert "<script>" not in highlighted


class StubPlan:
    def model_dump_json(self, *, indent: int) -> str:
        return '{\n  "diagnosis_summary": {"text": "test"}\n}'


def verified_report() -> FaithfulnessReport:
    return FaithfulnessReport(
        unverified_tokens=(),
        segment_count=1,
        used_segment_ids=("S1",),
        unused_segments=(),
        unused_safety_segments=(),
    )


def stub_pipeline(monkeypatch, calls: list[object]) -> None:
    plan = StubPlan()
    translations = {"test": TranslationResult("తెలుగు", True, False)}

    def extract(source_text: str, *, client) -> StubPlan:
        calls.append(("extract_care_plan", source_text))
        return plan

    def translate(received_plan: StubPlan, *, client) -> dict[str, TranslationResult]:
        calls.append(("translate_plan_items", received_plan))
        return translations

    def english(
        received_plan: StubPlan,
        received_translations: dict[str, TranslationResult],
    ) -> str:
        calls.append(("render_english", received_plan, received_translations))
        return "Metformin 500 mg"

    def check(
        received_plan: StubPlan,
        rendered: str,
        source_text: str,
        *,
        check_text_fields: bool = True,
        translation_review_reasons: tuple[str, ...] = (),
    ) -> FaithfulnessReport:
        calls.append(("check_faithfulness", rendered, check_text_fields))
        report = verified_report()
        return FaithfulnessReport(
            **{
                **report.__dict__,
                "translation_review_reasons": translation_review_reasons,
            }
        )

    def telugu(
        received_plan: StubPlan,
        received_translations: dict[str, TranslationResult],
    ) -> str:
        calls.append(("render_telugu", received_plan, received_translations))
        return "Metformin 500 mg మందు"

    monkeypatch.setattr(web, "extract_care_plan", extract)
    monkeypatch.setattr(web, "translate_plan_items", translate)
    monkeypatch.setattr(web, "create_model_client", lambda: object())
    monkeypatch.setattr(web, "render_english", english)
    monkeypatch.setattr(web, "render_telugu", telugu)
    monkeypatch.setattr(web, "check_faithfulness", check)


def test_post_renders_both_languages_and_uses_cli_pipeline_order(monkeypatch) -> None:
    calls: list[object] = []
    stub_pipeline(monkeypatch, calls)

    response = TestClient(web.app).post("/", data={"summary_text": "Sample discharge summary."})

    assert response.status_code == 200
    assert "VERIFIED" in response.text
    assert "Metformin 500 mg" in response.text
    assert "తెలుగు" in response.text
    assert "Coverage: 1/1 source segments used" in response.text
    assert "Care plan JSON" in response.text
    assert "Source summary" in response.text
    assert [call[0] for call in calls] == [
        "extract_care_plan",
        "translate_plan_items",
        "render_english",
        "check_faithfulness",
        "render_telugu",
        "check_faithfulness",
    ]
    assert calls[-1] == ("check_faithfulness", "Metformin 500 mg మందు", False)


def test_empty_summary_returns_plain_400() -> None:
    response = TestClient(web.app).post("/", data={"summary_text": " \n "})

    assert response.status_code == 400
    assert response.text == "Paste a discharge summary or upload a non-empty .txt file."
    assert response.headers["content-type"].startswith("text/plain")


def test_upload_accepts_txt_file(monkeypatch) -> None:
    calls: list[object] = []
    stub_pipeline(monkeypatch, calls)

    response = TestClient(web.app).post(
        "/",
        files={"summary_file": ("summary.txt", b"Uploaded summary.", "text/plain")},
    )

    assert response.status_code == 200
    assert calls[0] == ("extract_care_plan", "Uploaded summary.")


def test_pipeline_exception_is_displayed_in_result_page(monkeypatch) -> None:
    def fail(source_text: str, *, client) -> None:
        raise RuntimeError("local model is unavailable")

    monkeypatch.setattr(web, "create_model_client", lambda: object())
    monkeypatch.setattr(web, "extract_care_plan", fail)

    response = TestClient(web.app).post("/", data={"summary_text": "Sample summary."})

    assert response.status_code == 500
    assert "Processing failed: local model is unavailable" in response.text
    assert "Sample summary." in response.text


def test_non_txt_upload_returns_plain_400() -> None:
    response = TestClient(web.app).post(
        "/",
        files={"summary_file": ("summary.pdf", b"not plain text", "application/pdf")},
    )

    assert response.status_code == 400
    assert response.text == "Please upload a .txt file."
