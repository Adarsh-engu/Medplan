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

The discharge summary in `samples/discharge_001.txt` is synthetic and contains
no real patient data.

## Telugu rendering

Use `python -m medplain run samples/discharge_001.txt --lang te` to print both
the English and deterministic Telugu renderings. Add `--translate` to translate
free-text items one at a time with the configured OpenAI-compatible backend;
`LLM_TRANSLATE_MODEL` selects the translation model and defaults to `LLM_MODEL`.
Unsupported medication phrases are shown in brackets and marked `needs_review`.
Without `--translate`, free-text items show their original source sentence and
are marked `needs_translation_review`.

Machine-translated lines are marked `machine translated, please verify`.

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

## Web interface

Install the web dependencies on Windows (or any supported platform):

```powershell
python -m pip install -e ".[dev,web]"
```

Start the local app with this exact command:

```powershell
python -m uvicorn medplain.web:app --reload
```

Open `http://127.0.0.1:8000` in your browser. The form accepts pasted text or
a `.txt` upload and shows English and Telugu results, coverage, and the final
verdict. The app uses the configured local LLM backend; make sure it is running
and that `LLM_BASE_URL` and `LLM_MODEL` are set if you do not use the defaults.
