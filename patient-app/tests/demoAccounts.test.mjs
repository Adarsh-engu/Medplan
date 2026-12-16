import assert from 'node:assert/strict';
import test from 'node:test';

import {
  BUNDLED_PATIENT_ACCOUNTS,
  fetchPatientAccounts,
  mergePatientAccounts,
} from '../src/demoAccounts.ts';

const host = 'http://127.0.0.1:8000';
const verifiedGeneration = {
  status: 'ready',
  english: 'English plan.',
  telugu: 'తెలుగు ప్రణాళిక.',
  timetable: [{ medicine: 'Metformin', dose: '500 mg', frequency: 'twice daily', duration: '', slots: null }],
  pdf: 'data:application/pdf;base64,JVBERi0xLjQK',
};

function mockServer(t, implementation) {
  process.env.EXPO_PUBLIC_MEDPLAIN_API_URL = host;
  t.mock.method(globalThis, 'fetch', implementation);
}

test('login accounts are loaded from the patient list endpoint', async (t) => {
  mockServer(t, async (url, init) => {
    assert.equal(url, `${host}/api/patients`);
    assert.equal(init.method, undefined);
    return Response.json({
      patients: [
        {
          id: 'patient-a',
          dataId: 'patient-a',
          name: 'Patient A',
          role: 'patient',
          language: 'te',
        },
        {
          id: 'patient-created-demo',
          dataId: 'patient-created-demo',
          name: 'A. Patient',
          role: 'patient',
          language: 'en',
          diagnosis: 'Type 2 diabetes',
          generation: verifiedGeneration,
        },
      ],
    });
  });

  const accounts = await fetchPatientAccounts();
  assert.equal(accounts.length, 2);
  assert.equal(accounts[0].dataId, 'patient-a');
  assert.equal(accounts[1].name, 'A. Patient');
  assert.equal(accounts[1].isCreated, true);
  assert.deepEqual(accounts[1].generation, verifiedGeneration);
});

test('flagged account entries do not need or accept plan artifacts', async (t) => {
  mockServer(t, async () => Response.json({
    patients: [{
      id: 'patient-created-held',
      dataId: 'patient-created-held',
      name: 'Held Patient',
      role: 'patient',
      language: 'en',
      generation: {
        status: 'failed',
        message: 'The server flagged this plan.',
        flags: ['Missing stop-medicine instruction.'],
      },
    }],
  }));

  const [account] = await fetchPatientAccounts();
  assert.deepEqual(account.generation, {
    status: 'failed',
    message: 'The server flagged this plan.',
    flags: ['Missing stop-medicine instruction.'],
  });
  assert.ok(!('english' in account.generation));
});

test('malformed account lists are rejected', async (t) => {
  mockServer(t, async () => Response.json({ patients: [{ id: 'not-an-account' }] }));
  await assert.rejects(fetchPatientAccounts(), /invalid account/i);
});

test('login accounts always include bundled patients and prefer server ID collisions', () => {
  const serverPatientA = {
    ...BUNDLED_PATIENT_ACCOUNTS[0],
    name: 'Server Patient A',
    generation: {
      status: 'failed',
      message: 'Plan held for review.',
      flags: ['Review required.'],
    },
  };
  const serverPatient = {
    id: 'patient-created-demo',
    dataId: 'patient-created-demo',
    name: 'Assigned Patient',
    role: 'patient',
    language: 'en',
    isCreated: true,
  };

  const accounts = mergePatientAccounts([serverPatientA, serverPatient]);

  assert.deepEqual(accounts.map(({ id }) => id), [
    'patient-a',
    'patient-b',
    'patient-created-demo',
  ]);
  assert.equal(accounts[0].name, 'Server Patient A');
  assert.deepEqual(accounts[0].generation, serverPatientA.generation);
  assert.equal(accounts[1].name, 'Patient B');
  assert.equal(accounts[1].language, 'en');
  assert.equal(accounts[2].name, 'Assigned Patient');
});
