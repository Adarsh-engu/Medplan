from pathlib import Path

from medplain import cli
from medplain.planner import NeedsReview


def test_run_debug_prints_raw_ollama_output(tmp_path: Path, monkeypatch, capsys) -> None:
    summary = tmp_path / "summary.txt"
    summary.write_text("Synthetic summary", encoding="utf-8")
    raw_output = "  {not json}\n"

    def fake_extract(source_text: str, *, raw_output_callback=None):
        assert source_text == "Synthetic summary"
        assert raw_output_callback is not None
        raw_output_callback(raw_output)
        return NeedsReview(
            needs_review=True,
            raw_model_output=raw_output,
            reason="invalid JSON",
        )

    monkeypatch.setattr(cli, "extract_care_plan", fake_extract)

    assert cli.main(["run", str(summary), "--debug"]) == 1
    output = capsys.readouterr().out
    assert f"RAW OLLAMA STRING\n{raw_output}" in output


def test_run_without_debug_does_not_print_raw_ollama_header(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.txt"
    summary.write_text("Synthetic summary", encoding="utf-8")

    def fake_extract(source_text: str, *, raw_output_callback=None):
        assert raw_output_callback is None
        return NeedsReview(
            needs_review=True,
            raw_model_output="existing needs-review output",
            reason="invalid JSON",
        )

    monkeypatch.setattr(cli, "extract_care_plan", fake_extract)

    assert cli.main(["run", str(summary)]) == 1
    output = capsys.readouterr().out
    assert "RAW OLLAMA STRING" not in output
    assert "existing needs-review output" in output
