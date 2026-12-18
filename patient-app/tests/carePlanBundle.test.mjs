import assert from 'node:assert/strict';
import test from 'node:test';

import {
  refreshAccountsState,
  resolvePatientBundleForAccount,
} from '../src/carePlanBundle.ts';
import {
  fetchPatientAccounts,
  mergePatientAccounts,
} from '../src/demoAccounts.ts';
import { planTextInLanguage } from '../src/hooks/planLanguage.ts';
import { patientFlagText } from '../src/patientCopy.ts';

const baseReadyGeneration = {
  status: 'ready',
  english: 'English care plan summary.',
  telugu: 'తెలుగు సంరక్షణ ప్రణాళిక.',
  timetable: [
    {
      medicine: 'Metformin',
      dose: '500 mg',
      frequency: 'twice daily',
      duration: '14 days',
      slots: { morning: '500 mg', afternoon: '', night: '500 mg', asNeeded: '' },
    },
  ],
  pdf: 'data:application/pdf;base64,JVBERi0xLjQK',
};

test('structured carePlan fields are preserved when returned on a ready server account', () => {
  const account = {
    id: 'patient-created-1',
    name: 'Maya Rao',
    role: 'patient',
    dataId: 'patient-created-1',
    language: 'en',
    diagnosis: 'Post-op recovery',
    generation: {
      ...baseReadyGeneration,
      carePlan: {
        diagnosis_summary: {
          text: 'Recovering after surgery.',
          source_quote: 'Recovering after surgery.',
        },
        medications: [
          {
            name: 'Metformin',
            dose: '500 mg',
            frequency: 'twice daily',
            duration_days: 14,
            duration_text: '14 days',
            route: 'by mouth',
            with_food: true,
            plain_language_purpose: 'keeps blood sugar steady',
            source_quote: 'Metformin 500 mg by mouth twice daily with food for 14 days.',
          },
          {
            name: 'Levothyroxine',
            dose: '50 mcg',
            frequency: 'once daily',
            duration_days: null,
            duration_text: null,
            route: null,
            with_food: false,
            plain_language_purpose: null,
            source_quote: 'Levothyroxine 50 mcg once daily on an empty stomach.',
          },
          {
            name: 'Paracetamol',
            dose: '500 mg',
            frequency: 'as needed',
            duration_days: 3,
            duration_text: null,
            route: 'oral',
            with_food: null,
            source_quote: 'Paracetamol 500 mg oral as needed for 3 days.',
          },
        ],
        stop_medicines: [{ text: 'Aspirin 81 mg', source_quote: 'Stop Aspirin 81 mg.' }],
        continue_previous_medications: true,
        warnings: [
          { text: 'Call for fever above 38 C.', source_quote: 'Call for fever above 38 C.' },
          { text: 'Diagnostic note', source_quote: 'Diagnostic note', diagnostic: true },
        ],
        diet: [{ text: 'Low-salt balanced meals.', source_quote: 'Low-salt balanced meals.' }],
        activity: [{ text: 'Walk 15 minutes daily.', source_quote: 'Walk 15 minutes daily.' }],
        lifestyle_advice: [{ text: 'Avoid smoking.', source_quote: 'Avoid smoking.' }],
        instructions: [{ text: 'Avoid lifting over 5 kg.', source_quote: 'Avoid lifting over 5 kg.' }],
        wound_care: [{ text: 'Keep dressing dry.', source_quote: 'Keep dressing dry.' }],
        follow_ups: [
          {
            instruction: 'Surgical OPD review',
            when: 'in 1 week',
            bring: ['blood sugar log', 'medication list'],
            source_quote: 'Surgical OPD review in 1 week.',
          },
        ],
        other_advice: [{ text: 'Store medicines away from heat.', source_quote: 'Store medicines away from heat.' }],
        allergies: [{ text: 'Penicillin rash.' }],
        restrictions: [{ text: 'No driving for 1 week.' }],
        condition_on_discharge: [{ text: 'Stable and walking.', source_quote: 'Stable and walking.' }],
      },
    },
  };

  const bundle = resolvePatientBundleForAccount('patient-created-1', [account], undefined);
  assert.ok(bundle);
  assert.equal(bundle.hasStructuredCarePlan, true);
  assert.equal(bundle.diagnosisSummary.text, 'Recovering after surgery.');
  assert.equal(bundle.medications.length, 3);
  assert.equal(bundle.medications[0].with_food, true);
  assert.equal(bundle.medications[0].plain_language_purpose, 'keeps blood sugar steady');
  assert.equal(bundle.medications[1].with_food, false);
  assert.equal(bundle.medications[2].with_food, null);
  assert.equal(bundle.stopMedicines[0].text, 'Aspirin 81 mg');
  assert.equal(bundle.continuePreviousMedications, true);
  assert.deepEqual(bundle.warnings.map((w) => w.text), ['Call for fever above 38 C.']);
  assert.deepEqual(bundle.diet.map((d) => d.text), ['Low-salt balanced meals.']);
  assert.deepEqual(bundle.activity?.map((a) => a.text), ['Walk 15 minutes daily.']);
  assert.deepEqual(bundle.lifestyleAdvice.map((l) => l.text), ['Avoid smoking.']);
  assert.deepEqual(bundle.instructions.map((i) => i.text), ['Avoid lifting over 5 kg.']);
  assert.deepEqual(bundle.woundCare.map((w) => w.text), ['Keep dressing dry.']);
  assert.deepEqual(bundle.followUps[0].bring, ['blood sugar log', 'medication list']);
  assert.deepEqual(bundle.otherAdvice?.map((o) => o.text), ['Store medicines away from heat.']);
  assert.deepEqual(bundle.allergies?.map((a) => a.text), ['Penicillin rash.']);
  assert.deepEqual(bundle.restrictions?.map((r) => r.text), ['No driving for 1 week.']);
  assert.deepEqual(bundle.conditionOnDischarge?.map((c) => c.text), ['Stable and walking.']);
});

test('missing optional fields and with_food true/false/null format cleanly without inventing negatives', () => {
  const bundle = resolvePatientBundleForAccount(
    'patient-created-2',
    [
      {
        id: 'patient-created-2',
        name: 'A. Patient',
        role: 'patient',
        dataId: 'patient-created-2',
        language: 'en',
        generation: {
          ...baseReadyGeneration,
          carePlan: {
            medications: [
              {
                name: 'DrugWithFood',
                dose: '10 mg',
                frequency: 'once daily',
                duration_days: null,
                duration_text: null,
                route: null,
                with_food: true,
                source_quote: 'DrugWithFood 10 mg once daily with food.',
              },
              {
                name: 'DrugWithoutFood',
                dose: '20 mg',
                frequency: 'once daily',
                duration_days: null,
                duration_text: null,
                route: null,
                with_food: false,
                source_quote: 'DrugWithoutFood 20 mg once daily without food.',
              },
              {
                name: 'DrugUnknownFood',
                dose: '30 mg',
                frequency: 'once daily',
                duration_days: null,
                duration_text: null,
                route: null,
                with_food: null,
                source_quote: 'DrugUnknownFood 30 mg once daily.',
              },
            ],
            diet: [{ text: 'Eat soft foods.', source_quote: 'Eat soft foods.' }],
            activity: [{ text: 'Short walks daily.', source_quote: 'Short walks daily.' }],
            follow_ups: [
              {
                instruction: 'Clinic check',
                when: null,
                bring: ['discharge papers'],
                source_quote: 'Clinic check; bring discharge papers.',
              },
            ],
          },
        },
      },
    ],
    undefined,
  );

  assert.ok(bundle);
  const rendered = planTextInLanguage({ ...bundle, patientTextEn: undefined, patientText: '' }, 'en');
  assert.ok(rendered);
  assert.match(rendered, /DrugWithFood: Take 10 mg once daily with food\./);
  assert.match(rendered, /DrugWithoutFood: Take 20 mg once daily without food\./);
  assert.match(rendered, /DrugUnknownFood: Take 30 mg once daily\./);
  assert.ok(!rendered.includes('DrugUnknownFood: Take 30 mg once daily without food'));
  assert.match(rendered, /\nDiet\n- Eat soft foods\./);
  assert.match(rendered, /\nActivity & lifestyle\n- Short walks daily\./);
  assert.match(rendered, /- Clinic check Bring: discharge papers\./);
});

test('current API response without carePlan remains supported and keeps hasStructuredCarePlan false', async (t) => {
  process.env.EXPO_PUBLIC_MEDPLAIN_API_URL = 'http://127.0.0.1:8000';
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({
      patients: [
        {
          id: 'patient-created-legacy',
          dataId: 'patient-created-legacy',
          name: 'Legacy Patient',
          role: 'patient',
          language: 'en',
          diagnosis: 'Type 2 diabetes',
          generation: baseReadyGeneration,
        },
      ],
    }),
  );

  const accounts = await fetchPatientAccounts();
  const bundle = resolvePatientBundleForAccount('patient-created-legacy', accounts, undefined);
  assert.ok(bundle);
  assert.equal(bundle.review.verified, true);
  assert.equal(bundle.hasStructuredCarePlan, false);
  assert.equal(bundle.patientTextEn, baseReadyGeneration.english);
  assert.equal(bundle.patientTextTe, baseReadyGeneration.telugu);
});

test('held server-created accounts withhold clinical content and translate flags safely', () => {
  const rawFlag = 'Checker could not trace "750 mg" to the discharge summary.';
  const heldAccount = {
    id: 'patient-created-held',
    name: 'Held Patient',
    role: 'patient',
    dataId: 'patient-created-held',
    language: 'en',
    generation: {
      status: 'failed',
      message: 'The server flagged this plan and withheld its artifacts.',
      flags: [rawFlag],
    },
  };

  const bundle = resolvePatientBundleForAccount('patient-created-held', [heldAccount], undefined);
  assert.ok(bundle);
  assert.equal(bundle.review.verified, false);
  assert.deepEqual(bundle.medications, []);
  assert.equal(bundle.patientText, '');
  assert.equal(bundle.fridgePdf, null);
  assert.equal(bundle.review.flags[0], rawFlag);

  const patientText = patientFlagText(bundle.review.flags[0]);
  assert.ok(!patientText.includes('Checker'));
  assert.match(patientText, /"750 mg"/);
});

test('refreshing a released plan into a held plan immediately withholds stale verified content', async () => {
  const releasedAccount = {
    id: 'patient-created-1',
    name: 'Maya Rao',
    role: 'patient',
    dataId: 'patient-created-1',
    language: 'en',
    diagnosis: 'Type 2 diabetes',
    generation: baseReadyGeneration,
  };
  const initialBundle = resolvePatientBundleForAccount(
    'patient-created-1',
    [releasedAccount],
    undefined,
  );
  assert.equal(initialBundle?.review.verified, true);
  assert.equal(initialBundle?.patientTextEn, baseReadyGeneration.english);

  const heldServerAccount = {
    id: 'patient-created-1',
    name: 'Maya Rao',
    role: 'patient',
    dataId: 'patient-created-1',
    language: 'en',
    generation: {
      status: 'failed',
      message: 'The server flagged this plan and withheld its artifacts.',
      flags: ['Unused safety instruction: Seek urgent care for chest pain.'],
    },
  };

  const outcome = await refreshAccountsState(
    [releasedAccount],
    'patient-created-1',
    async () => [heldServerAccount],
    mergePatientAccounts,
  );

  assert.equal(outcome.error, null);
  assert.equal(outcome.refreshedCurrentUser?.generation?.status, 'failed');

  const refreshedBundle = resolvePatientBundleForAccount(
    'patient-created-1',
    outcome.accounts,
    undefined,
  );
  assert.ok(refreshedBundle);
  assert.equal(refreshedBundle.review.verified, false);
  assert.equal(refreshedBundle.patientText, '');
  assert.equal(refreshedBundle.patientTextEn, undefined);
  assert.equal(refreshedBundle.patientTextTe, undefined);
  assert.deepEqual(refreshedBundle.timetable, []);
  assert.equal(refreshedBundle.fridgePdf, null);
});

test('refresh network failure handles errors gracefully without crashing', async () => {
  const existingAccount = {
    id: 'patient-created-1',
    name: 'Maya Rao',
    role: 'patient',
    dataId: 'patient-created-1',
    language: 'en',
    generation: baseReadyGeneration,
  };

  const outcome = await refreshAccountsState(
    [existingAccount],
    'patient-created-1',
    async () => {
      throw new Error('The patient account request timed out. Check the demo server and retry.');
    },
    mergePatientAccounts,
  );

  assert.match(outcome.error ?? '', /timed out/i);
  assert.deepEqual(outcome.accounts, [existingAccount]);
  assert.equal(outcome.refreshedCurrentUser, undefined);
});
