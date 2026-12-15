# medplain

`medplain` provides Pydantic schemas for representing care plans extracted from
hospital discharge summaries. Every extracted item includes a source quote that
must exactly match a substring of the original summary.

## Requirements

- Python 3.11+

## Install

```bash
python -m pip install -e ".[dev]"
```

## Validate a care plan

Pass the original summary text in Pydantic's validation context as `source_text`.
Validation fails if a quote is missing, is not a string, or is not a verbatim
substring of that text.

```python
from medplain.schema import CarePlan

summary = "The patient should take metformin 500 mg twice daily with food."
plan = CarePlan.model_validate(
    {
        "diagnosis_summary": {
            "text": "Type 2 diabetes mellitus.",
            "source_quote": "Type 2 diabetes mellitus.",
        },
        "medications": [
            {
                "name": "metformin",
                "dose": "500 mg",
                "frequency": "twice daily",
                "duration_days": None,
                "with_food": True,
                "source_quote": "metformin 500 mg twice daily with food",
            }
        ],
        "warnings": [],
        "follow_ups": [],
        "lifestyle_advice": [],
    },
    context={"source_text": summary},
)
```

Run tests and lint:

```bash
pytest
ruff check .
```

The synthetic discharge summary used by regression tests is
`tests/fixtures/discharge_001.txt`; its patient and hospital are invented.

## Telugu rendering

Use `python -m medplain run tests/fixtures/discharge_001.txt --lang te` to print both
the English and Telugu renderings. Translation uses one JSON-array completion for
all uncached strings in the plan, with per-string fallback if the batch response
is malformed. Successful translations are cached in `.cache/translate/`.
`GEMINI_TRANSLATE_MODEL` defaults to `gemini-3.5-flash-lite` and
`GROQ_TRANSLATE_MODEL` defaults to `llama-3.1-8b-instant`; set either variable in
`.env` to override that provider's translation model. Translation requests use
a 25-second read timeout. Each CLI run reports translation model calls and
translation-cache hits.

Unsupported or unverified translations fall back to source text and mark the
Telugu result for review; a machine-translated line is not automatically
clinically verified.

Every Telugu string must be reviewed by a native speaker before use.

## Extract with an LLM

`extract_care_plan` uses an OpenAI-compatible chat completions API. By default,
it connects to Ollama at `http://localhost:11434/v1` with model `llama3.1:8b`.
Set `LLM_BASE_URL` and `LLM_MODEL` to use another compatible backend; set
`LLM_API_KEY` (or `OPENAI_API_KEY`) when the backend requires a key.

```python
from medplain.planner import NeedsReview, extract_care_plan

result = extract_care_plan(summary)
if isinstance(result, NeedsReview):
    print(result.raw_model_output)
else:
    print(result.model_dump())
```

Invalid model output is retried once. If it still fails validation, the planner
returns `NeedsReview` with the final raw model output.

The CLI and web app use the Gemini/Groq provider router. Configure
`LLM_PROVIDER_ORDER`, provider API keys, endpoints, and extraction models in
`.env` using `.env.example` as a template. Provider-specific translation models
are configurable with `GEMINI_TRANSLATE_MODEL` and `GROQ_TRANSLATE_MODEL`.
The competition pack is read from `H2_DATA_DIR` in `.env`, defaulting to
`data/H2_Discharge_Summary_to_Care_Plan`; organiser data stays local and ignored by Git.

## Organizer submissions

Export dev predictions to a separate file, or create the test submission at the
organizer's default path:

```bash
python -m medplain submit --split dev --out dev_predictions.jsonl
python -m medplain submit --split test
python -m medplain submit --check --file submission/H2_predictions.jsonl
```

The checker defaults to the test ID list; pass `--split dev` to check a dev
export. Every requested ID is written once. A summary that fails extraction or
translation receives a minimal valid prediction so the batch continues.

## Web interface

Install the web dependencies on Windows (or any supported platform):

```powershell
python -m pip install -e ".[dev,web]"
```

Start the local app with this exact command:

```powershell
python -m uvicorn medplain.web:app --host 0.0.0.0 --port 8000 --reload
```

Open `http://localhost:8000` in your browser, or use this computer's LAN IP on
a phone connected to the same Wi-Fi. The form accepts pasted text or a `.txt`
upload and shows English and Telugu results, coverage, and the final verdict.
`POST /api/plan` accepts JSON with `language` (`en` or `te`), `diagnosis`, and
`discharge_summary`; verified responses include both plans, the timetable, and
the fridge-sheet PDF data URI. Flagged responses include reasons and omit those
artifacts. Configure provider credentials and models in `.env`.
