import assert from 'node:assert/strict';
import test from 'node:test';

import { isPlanGeneration, requestPlan } from '../src/planApi.ts';

const input = {
  name: 'Synthetic test', age: 42, language: 'te', diagnosis: 'Test diagnosis',
  dischargeSummary: 'Fictional discharge summary.',
};
const host = 'http://127.0.0.1:8000';
const verified = {
  faithfulness_status: 'verified', english_plan: 'English test plan.', telugu_plan: 'తెలుగు',
  timetable: [{ medicine: 'Demo', dose: '', duration: '', frequency: '', slots: null }],
  fridge_sheet: 'data:application/pdf;base64,JVBERi0xLjQK',
};

function mockServer(t, implementation) {
  process.env.EXPO_PUBLIC_MEDPLAIN_API_URL = host;
  t.mock.method(globalThis, 'fetch', implementation);
}

test('verified API data populates both languages and artifacts', async (t) => {
  mockServer(t, async (url, init) => {
    assert.equal(url, `${host}/api/plan`);
    assert.equal(init.method, 'POST');
    assert.deepEqual(JSON.parse(init.body), {
      language: 'te', diagnosis: input.diagnosis, discharge_summary: input.dischargeSummary,
    });
    return Response.json(verified);
  });
  const result = await requestPlan(input);
  assert.deepEqual(result, {
    status: 'ready', english: verified.english_plan, telugu: verified.telugu_plan,
    timetable: verified.timetable, pdf: verified.fridge_sheet,
  });
  assert.ok(isPlanGeneration(JSON.parse(JSON.stringify(result))));
});

test('flagged response never produces artifacts even if the server sends some', async (t) => {
  mockServer(t, async () => Response.json({
    ...verified, faithfulness_status: 'flagged', flag_reasons: ['Review the source.'],
  }));
  const result = await requestPlan(input);
  assert.equal(result.status, 'failed');
  assert.deepEqual(result.flags, ['Review the source.']);
  assert.ok(!('english' in result));
});

test('incomplete verified response is rejected instead of falling back to a sample', async (t) => {
  mockServer(t, async () => Response.json({ ...verified, telugu_plan: '' }));
  assert.equal((await requestPlan(input)).status, 'failed');
});

test('network errors leave the patient without a generated plan', async (t) => {
  mockServer(t, async () => { throw new TypeError('Network request failed'); });
  assert.deepEqual(await requestPlan(input), {
    status: 'failed', message: 'Network request failed',
  });
});

test('timeout aborts the request and returns failure', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  mockServer(t, (_url, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(new Error('Cancelled')), { once: true });
  }));
  const pending = requestPlan(input);
  t.mock.timers.tick(85_000);
  const result = await pending;
  assert.equal(result.status, 'failed');
  assert.match(result.message, /timed out/i);
});
