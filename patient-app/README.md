# Patient app

Expo Router app with Plan, Timetable, Fridge sheet, and Voice tabs. Patient
accounts come from `GET /api/patients` on the MedPlan server; the login screen
loads them on entry and supports pull-to-refresh. Assign a generated plan from
the web dashboard to make a new patient account appear in the app.

The app is read-only. It does not accept discharge summaries, create accounts,
generate plans, or approve plans. A flagged plan remains held until the existing
web `/review` flow records a matching clinician review. The app only receives
patient-facing artifacts after the server returns a verified or reviewed plan.

For the local-network demo, start the backend from the repository root, join the
same trusted Wi-Fi from the phone, and start Expo from `patient-app`:

```powershell
$env:EXPO_PUBLIC_MEDPLAIN_API_URL = 'http://YOUR-LAPTOP-LAN-IP:8000'
npm install
npx expo start
```

The backend stores assigned demo accounts in `.cache/patient-accounts.jsonl`.
The patient endpoint is unauthenticated and intended only for synthetic data on
a trusted local network. Do not expose it to the internet or enter real patient
information.

## Generate demo data

Configure the repository's model providers in the root `.env`, then run:

```powershell
python scripts\generate_demo_data.py
```

To regenerate only Patient B using the existing synthetic summary, without
rewriting Patient A, run `python scripts\generate_demo_data.py --patient
patient-b`. If the original synthetic source is outside the default
`samples/discharge_001.txt` path, pass `--patient-b-summary` followed by its
path. Bundled sample plans remain in `src/data/`.

## Checks

```powershell
node --test
npx expo lint
npx tsc --noEmit
```
