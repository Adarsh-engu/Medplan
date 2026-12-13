# medplain Project Handoff

## What this project does

1. Extracts a patient-friendly care plan from a hospital discharge summary.
2. Uses Pydantic models to validate fields and verbatim source quotes.
3. Parses medication lines and labelled sections deterministically, with an LLM used for diagnosis prose.
4. Renders English and Telugu plans and checks grounding, coverage, required content, and translation review.
5. Provides a command-line runner and a minimal FastAPI/Jinja2 web interface.

## Setup and commands

Requires Python 3.11 or newer. From the repository root in PowerShell:

```powershell
python -m pip install -e ".[dev,web]"
Copy-Item .env.example .env
# Add real provider credentials to .env; never commit or paste that file.
```

Tests and lint:

```powershell
python -m pytest -q
ruff check .
git diff --check
```

Run extraction and English rendering:

```powershell
python -m medplain run tests\fixtures\discharge_001.txt
```

Run with Telugu translation; `--debug` prints the raw extraction response:

```powershell
python -m medplain run tests\fixtures\discharge_001.txt --lang te
python -m medplain run tests\fixtures\discharge_001.txt --lang te --debug
```

Start the web app:

```powershell
python -m uvicorn medplain.web:app --reload
```

Open `http://127.0.0.1:8000`. The app accepts pasted summary text or a `.txt` upload.

## File layout

```text
.
|-- .env.example                 # Placeholder provider settings; no credentials
|-- README.md                    # User-facing setup and usage (some model details need updating)
|-- PLAN.md                      # This engineering handoff
|-- pyproject.toml               # Python >=3.11, dependencies, packaging, pytest and Ruff config
|-- tests/fixtures/              # Fully invented synthetic discharge summaries for regression tests
|-- src/medplain/
|   |-- __init__.py              # Package metadata/docstring
|   |-- __main__.py              # Enables `python -m medplain`
|   |-- organizer_data.py        # Resolves H2_DATA_DIR and reads organiser IDs, summaries, reference CSV
|   |-- submit.py                # Builds, checks, and writes organiser JSONL submissions
|   |-- schema.py                # Pydantic v2 care-plan types and source-quote validation
|   |-- planner.py               # Numbered segments, deterministic medication/section parsing,
|   |                               # candidate rejection logs, diagnosis LLM call, quote bounds
|   |-- model.py                 # Gemini/Groq key rotation, transient-error failover, timeouts
|   |-- safety.py                # Shared clinical safety-cue regex
|   |-- check.py                 # Grounding, required-section, coverage, and review verdicts
|   |-- render_english.py        # Deterministic English patient render
|   |-- render_telugu.py         # Telugu render with protected terms and whole-item fallbacks
|   |-- render_utils.py          # Removes segment citations from patient-facing output only
|   |-- telugu_terms.py          # Supported fixed Telugu phrase lookups
|   |-- translate_te.py          # Batched/cached Telugu translation, masking, guards, review reasons
|   |-- cli.py                   # `run` command, dotenv loading, pipeline output and verdicts
|   |-- web.py                   # FastAPI routes and pipeline orchestration
|   `-- templates/index.html     # Single-page Jinja2 web UI
`-- tests/
    |-- test_schema.py           # Schema and quote invariants
    |-- test_planner.py          # Parsing, deterministic extraction, and model planner tests
    |-- test_model.py            # Provider rotation, error handling, and timeout tests
    |-- test_render_check.py     # English render and faithfulness tests
    |-- test_render_telugu.py    # Telugu output, review state, and citation tests
    |-- test_translate_te.py     # Translation masking and language guard tests
    |-- test_cli.py              # CLI behavior and dotenv tests
    |-- test_submit.py           # Submission mapping, JSONL validation, and failure fallback
    `-- test_web.py              # Route behavior with a stubbed pipeline
```

## Conventions and invariants

- Keep application code under `src/medplain`; tests live under `tests/`. Use Python 3.11-compatible type hints, Pydantic v2, pytest, and Ruff (100-character line length).
- `CarePlan` and nested models forbid extra fields. Every extracted item has a verbatim `source_quote`; validate plans with `context={"source_text": raw_summary}`.
- Prefer deterministic parsing for medication details and labelled sections. The extraction model supplies diagnosis prose; do not let model-generated medication fields override parsed source details.
- Never infer clinical advice. Preserve source evidence and segment IDs in the plan/provenance, but strip segment citations from every patient-facing render.
- Translation must preserve protected medication names, doses, units, and doctor names. A failed translation is a review condition; do not embed review markers or partial English inside a translated patient sentence.
- Only common English stoplist words/phrases indicate untranslated text; arbitrary Latin names and all-caps facility codes are allowed.
- The model router retries 429s, 5xx, timeouts, and connection failures across configured keys/providers. Non-429 4xx errors (including 404/model-not-found) must fail immediately. Extraction timeouts are 20 seconds to connect and 60 seconds to read; translation reads time out after 25 seconds; SDK retries are disabled.
- Telugu translations are batched as ordered JSON arrays, validated per item, and fall back to per-string translation only for malformed batches or failed item guards. Successful outputs are cached under `.cache/translate/` by language and exact source text.
- Keep `.env` local and untracked. `.env.example` contains placeholders only. Samples must remain synthetic and contain no real patient data.

## Status

### Finished

- Python package scaffold, schemas, synthetic samples, CLI, web UI, renderers, and pytest/Ruff setup.
- Deterministic medication parsing/backfill and labelled-section mapping; missing medication candidates and required sections affect review status.
- Stop-medicine names/strengths, wound-care bullets, other care-instruction bullets, continuation of previous medicines, and follow-up bring lists are extracted deterministically in the planner.
- Medication candidates are rejected when their names match lab/vital, diet/activity, or instruction patterns, or when they lack a dosage form, unit dose, or positive drug-reference match. Reference aliases also provide patient-friendly purpose text.
- Organiser CSV and summary reads go through `organizer_data.py`, resolving `H2_DATA_DIR` from project `.env` or defaulting to `data/H2_Discharge_Summary_to_Care_Plan`.
- Source quotes longer than 300 characters are reduced to a <=300-character verbatim fragment around supporting values.
- Ordered Gemini/Groq provider and key failover, explicit request timeouts, attempt diagnostics, and CLI loading of project-root `.env` without overriding process environment.
- Telugu translation batching, disk caching, provider-specific fast translation models, protected clinical terms, common-English guard, review-aware verdicts, and citation stripping in both patient renders.
- `submit` exports each organiser ID exactly once to JSONL, writes minimal valid objects for per-summary failures, and checks required fields, IDs, JSON syntax, and string limits before replacing the output.
- CLI and web use the same provider router; web loads project-root `.env` before pipeline execution. CLI reports translation call and cache-hit counts.
- Faithfulness comparison recognizes the listed medical forms (for example `hypothyroid`/`hypothyroidism`) while still rejecting unrelated invented words.
- Last validation before the current batching/cache work: `python -m pytest -q` passed 78 tests; `ruff check .` and `git diff --check` passed.

### In progress

- The working tree contains uncommitted implementation changes. Preserve them; inspect `git status --short` before editing or staging.
- `README.md` has been updated for translation batching and provider-specific models, but the Python API section still documents direct Ollama/OpenAI-compatible use separately from the CLI/web provider router.
- Dev planner run with diagnosis stubbed: 200 summaries processed, 0 raised, 892 medicines extracted against 895 truth medicines; 41 predictions did not match a truth generic for that summary.
- Latest validation: `python -m pytest -q` passed 107 tests; `ruff check .` and `git diff --check` passed. Minimal valid JSONL fixtures passed the checker against all 200 dev and 300 test IDs.

### Next

1. Run the test-split exporter with configured model credentials and validate its 300 records with the organiser evaluator.
2. Review the current uncommitted changes; do not stage `.env`, organiser data, or unrelated local artifacts.
3. Produce the required fresh-clone submission layout and confirm the archive contains no local data or credentials.


- This project is our entry for Zenith 2K26 problem HC-02. The organiser pack is in data/H2_Discharge_Summary_to_Care_Plan/ and must never be committed; data/, .env and .cache/ stay in .gitignore.
- The required deliverable is submission/H2_predictions.jsonl: one JSON object per line, one line per summary_id in data/test_ids.csv, 300 ids, scored by the organisers' evaluate.py. A malformed line means no score at all.
- The object shape is: summary_id, care_plan{medicines[name, dose, frequency, timing, duration, how_to_take_plain], stop_medicines, warning_signs, diet, activity, follow_ups[date as YYYY-MM-DD, with_whom, purpose], wound_care, other_advice}, plain_text_en, translation{language_code, text}, readability{metric, score}.
- data/gold_examples holds 50 reference care plans with care_plan.json, care_plan_en.txt and care_plan_hi.txt - that is the quality target.
- The submission zip is a fresh clone with only README.md, submission/, FULL_CODE/, .gitignore at the root.
- Scoring: 20% hidden-set score, 15% responsibility (must be positioned clinician-assisting with a human-in-the-loop and an escalation path), 15% fridge sheet, 20% problem framing, 25% technical soundness.
- Next step is the submit command that writes that file, then a full run over the 300 test ids.