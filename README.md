# medplain

`medplain` extracts patient care plans from hospital discharge summaries. Each
structured fact is tied to a verbatim source quote, and generated patient-facing
plans are checked for faithfulness before export. A flagged plan requires a
named human review before its human-facing artifacts can be exported.

The project contains a Python extraction pipeline and FastAPI app, plus an
Expo/React Native patient demo in `patient-app/`. Use synthetic or properly
authorized data; this prototype is not a substitute for clinical judgment.

## Requirements and setup

- Python 3.11 or newer
- Node.js and npm for the Expo patient app
- An OpenAI-compatible local model, or credentials for a configured cloud model provider
- The organiser data pack, if exporting or scoring organiser submissions

Create a virtual environment and install the Python development and web
dependencies from the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,web]"
Copy-Item .env.example .env
```

Edit `.env` before using a hosted model. Do not commit API keys.
The `.env` file is Git-ignored; keep it local.

## Organiser data pack

Download and extract the organiser-provided pack separately; it is not stored
in this repository. Set `H2_DATA_DIR` in `.env` to the **pack root directory**,
the directory that contains a `data` subdirectory. For example:

```dotenv
H2_DATA_DIR=D:/datasets/H2_Discharge_Summary_to_Care_Plan
```

The configured directory must contain `data/dev_ids.csv`,
`data/test_ids.csv`, `data/summaries/`, and `data/drug_reference.csv`.
`H2_DATA_DIR` must not point directly at the `data` subdirectory. If it is
unset, the application looks for `data/H2_Discharge_Summary_to_Care_Plan`
under the repository root.

The pack is read locally and is excluded from Git. Keep it private and follow
the organiser's data-handling rules.

## Model configuration

The web app and CLI use the provider router configured in `.env`:

- `LLM_PROVIDER_ORDER`: ordered provider list, normally `gemini,groq`
- `GEMINI_API_KEY`: Gemini API key; `GEMINI_API_KEYS` remains supported for multiple keys
- `GROQ_API_KEY`: Groq API key
- `GEMINI_BASE_URL`, `GEMINI_MODEL`, `GROQ_BASE_URL`, `GROQ_MODEL`: extraction provider endpoints and models
- `GEMINI_TRANSLATE_MODEL`, `GROQ_TRANSLATE_MODEL`: translation models

The default pipeline uses Gemini. Copy `.env.example` to `.env` and set
`GEMINI_API_KEY`; without a Gemini key, Gemini calls fail. The default
extraction model is `gemini-3.5-flash`; if that model is unavailable (HTTP
404), the router retries with `gemini-3.5-flash-lite`. Flash Lite is also the
default Gemini translation model. If no configured provider has a valid key,
every model call fails. Never commit `.env`.

Use `.env.example` as the complete variable template. For direct calls to
`extract_care_plan`, `LLM_BASE_URL` and `LLM_MODEL` select an OpenAI-compatible
backend; defaults are Ollama at `http://localhost:11434/v1` and
`llama3.1:8b`. Set `LLM_API_KEY` or `OPENAI_API_KEY` if that backend needs a
key. Configure only the provider credentials you intend to use.

## Run the extraction pipeline

Run a sample summary from the repository root:

```powershell
python -m medplain run samples\discharge_001.txt
python -m medplain run samples\discharge_001.txt --lang te --translate
python -m medplain run samples\discharge_001.txt --lang te --translate --fridge output\fridge.pdf
```

The command prints the structured plan, patient-facing rendering, and
faithfulness report. `--debug` prints the raw diagnosis-model response.
Translation is requested only when both `--lang te` and `--translate` are
specified. Translations that fail validation fall back to source text and are
marked for review; Telugu output should be reviewed by a fluent speaker before
clinical use.

The Python API can also validate a `CarePlan` directly. Pass the original
summary through Pydantic's validation context as `source_text`; every
`source_quote` must be a verbatim substring:

```python
from medplain.schema import CarePlan

plan = CarePlan.model_validate(data, context={"source_text": summary})
```

## Human review

The faithfulness gate prevents a flagged plan from reaching patient-facing
exports until someone records a named review and note. Record a review with the
summary ID and flags printed by the run:

```powershell
python -m medplain review --id H2S-EXAMPLE --reviewer "Reviewer Name" --note "Checked against the source summary."
```

Review records are stored in the local `reviews.jsonl` sidecar, separate from
the scored submission JSONL. The web interface also provides a review form for
flagged runs. Sign in at `/clinician/login` with the dashboard credentials
configured by `MEDPLAIN_CLINICIAN_USER` and `MEDPLAIN_CLINICIAN_PASSWORD`.
The `.env.example` demo defaults are `clinician` / `medplain-demo`; change them
before sharing the dashboard. Successful login sets a signed, HTTP-only session
cookie, and review submissions require a session-bound CSRF token. The logged-in
clinician identity is recorded alongside the reviewer's name. The patient app
does not receive this session and cannot approve plans. Set
`MEDPLAIN_SESSION_SECRET` to a random secret for deployments; the built-in
default is for local demos only.

## Web app and JSON API

Start the FastAPI app on all network interfaces:

```powershell
python -m uvicorn medplain.web:app --host 0.0.0.0 --port 8000
```

Or run `run_web.cmd` on Windows. Open `http://localhost:8000` on this computer.
To connect from a phone on the same trusted Wi-Fi, use the computer's LAN IP,
for example `http://192.168.1.20:8000`. The API allows cross-origin requests;
the endpoint is unauthenticated, so use it only on a trusted network and do
not expose it to the internet.

`POST /api/plan` accepts JSON with `language` (`en` or `te`), `diagnosis`, and
`discharge_summary`. It reuses the extraction, rendering, and faithfulness
pipeline. A verified response contains the English plan, Telugu plan,
timetable, and fridge-sheet PDF data URI. A flagged response contains the
faithfulness status and flag reasons, and omits those human-facing artifacts.
The diagnosis is request metadata; extraction is grounded in the discharge
summary.

The web dashboard also lets a clinician assign a generated plan to a patient
account. `GET /api/patients` returns the patient account list and each assigned
plan's current release state. A flagged plan remains held until its existing
`/review` sign-off is recorded; the account endpoint exposes no plan artifacts
before then. Assigned accounts are persisted in `.cache/patient-accounts.jsonl`.

Example request:

```json
{
  "language": "te",
  "diagnosis": "Type 2 diabetes",
  "discharge_summary": "Synthetic discharge summary text..."
}
```

## Patient app

The Expo Router app is under `patient-app/`. Install dependencies and start
Expo:

```powershell
Set-Location patient-app
npm install
npx expo start
```

The app has Plan, Timetable, Fridge sheet, and Voice tabs. It loads patient
accounts from `GET /api/patients` on login and on pull-to-refresh; assigning a
plan on the web dashboard makes that patient available without rebuilding the
app. The app is read-only and does not create or approve plans. For a phone
demo, run the backend on the same Wi-Fi and set the API URL before starting Expo:

```powershell
$env:EXPO_PUBLIC_MEDPLAIN_API_URL = 'http://192.168.1.20:8000'
npx expo start
```

Use your computer's LAN IP instead of the example address. Demo-account
selection is not API authentication. Use synthetic data only.

## Tests and lint

From the repository root:

```powershell
pytest
python -m ruff check .
```

The regression summary fixture is `tests/fixtures/discharge_001.txt`. The
standalone synthetic diabetes sample is `samples/discharge_001.txt`.

## Produce and validate an organiser submission

Export the test split to the default `submission/H2_predictions.jsonl`, or
write a separate development export:

```powershell
python -m medplain submit --split test
python -m medplain submit --split dev --out dev_predictions.jsonl
python -m medplain submit --check --file submission/H2_predictions.jsonl
python -m medplain submit --check --split dev --file dev_predictions.jsonl
```

The scored prediction JSONL retains the organiser's required keys; review
records are kept separately. A summary that fails processing is **skipped**,
not replaced with a minimal prediction. Its ID and reason are appended to the
matching `.failures.jsonl` sidecar (for example,
`submission/H2_predictions.failures.jsonl`), and the command exits nonzero.
The prediction file is then short and cannot pass the full submission check.
After resolving transient model or data errors, resume the same export:

```powershell
python -m medplain submit --split test --resume
```

`--resume` preserves completed prediction rows and retries IDs that are still
missing. Repeat it until the command completes without failures, then run
`submit --check`. Avoid starting a fresh export if you intend to preserve
completed rows; a run without `--resume` starts those output files over.
Optional controls include `--limit`, `--sleep`, and `--strict`.
