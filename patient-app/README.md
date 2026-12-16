# Patient app

Expo Router app with a local demo account picker and four patient tabs: Plan,
Timetable, Fridge sheet, and Voice. The four demo accounts are in
`src/demoAccounts.ts`. Sign-in is local state only; it does not call a server.

The two bundled demo patients use their existing local data. For a clinician-created
patient, the app calls `POST /api/plan` on the local FastAPI demo server. The app
shows a progress indicator while the synchronous request runs. Flagged responses,
network errors and timeouts leave the patient without generated artifacts; there
is no fallback sample. The local demo accounts are not authentication for the API.

For the live demo, run the backend on the laptop (`run_web.cmd` from the repo root),
join the same trusted Wi-Fi from the phone, and start Expo from `patient-app`:

```powershell
$env:EXPO_PUBLIC_MEDPLAIN_API_URL = 'http://YOUR-LAPTOP-LAN-IP:8000'
npx expo start
```

Use only synthetic data. The demo endpoint is unauthenticated and uses the local
network; do not put credentials in Expo public variables or expose it to the internet.

## Generate demo data

Configure the repository's model providers in the root `.env`, then run:

```powershell
python scripts\generate_demo_data.py
```

To regenerate only Patient B using the existing synthetic summary, without rewriting
Patient A, run `python scripts\generate_demo_data.py --patient patient-b`. If the
original synthetic source is outside the default `samples/discharge_001.txt` path,
pass `--patient-b-summary` followed by its path. The resulting B bundle keeps its
English default and includes both English and Telugu. Stop/continue sections appear
only when the source explicitly contains those instructions.

The script processes the existing synthetic diabetes discharge summary for
Patient B and a synthetic post-surgery summary for Patient A. It writes one
JSON bundle per patient under `src/data/`. It writes a PDF fridge sheet under
`assets/fridge-sheets/` only when the source checks pass. Flagged candidate
plans remain hidden from patient accounts until a clinician records a named
review and note. Reviews are persisted locally in AsyncStorage, keyed by
patient ID. Use “Clear saved reviews for testing” on the login screen to remove
them. If storage is unavailable, the app keeps the in-memory review state and
shows a storage warning. Generation does not alter files outside this folder.

## Run

```powershell
npm install
npx expo start
```

Choose any demo account on the login screen. Patient A uses Telugu and the
post-surgery plan; Patient B uses English and the chronic-condition plan.
Clinician demo accounts open the corresponding sample patient plan. These local
demo reviews are not clinical records and are not sent to the server.
