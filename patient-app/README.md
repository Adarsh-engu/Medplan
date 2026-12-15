# Patient app

Expo Router app with a local demo account picker and four patient tabs: Plan,
Timetable, Fridge sheet, and Voice. The four demo accounts are in
`src/demoAccounts.ts`. Sign-in is local state only; it does not call a server.

The current FastAPI app serves HTML at `GET /`, `POST /run`, and `POST /review`.
It does not expose a patient JSON API, login, timetable, PDF, or voice routes.
This app does not call or assume any backend endpoint. Its bundled demo data is
generated from the repository's existing extraction, translation, rendering,
faithfulness, and fridge-sheet pipeline.

## Generate demo data

Configure the repository's model providers in the root `.env`, then run:

```powershell
python scripts\generate_demo_data.py
```

The script processes the existing synthetic diabetes discharge summary for
Patient B and a synthetic post-surgery summary for Patient A. It writes one
JSON bundle per patient under `src/data/`. It writes a PDF fridge sheet under
`assets/fridge-sheets/` only when the source checks pass. Flagged candidate
plans remain hidden from patient accounts until a clinician records a named
review and note in the current app session. Generation does not alter files
outside this folder.

## Run

```powershell
npm install
npx expo start
```

Choose any demo account on the login screen. Patient A uses Telugu and the
post-surgery plan; Patient B uses English and the chronic-condition plan.
Clinician demo accounts open the corresponding sample patient plan. Any local
demo approval lasts only for the current app session and is not a clinical
record.
