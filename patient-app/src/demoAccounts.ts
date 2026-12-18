import type { BackendCarePlan, TimetableEntry } from './types/carePlan';

export type BundledPatientDataId = 'patient-a' | 'patient-b';
export type PatientDataId = BundledPatientDataId | `patient-created-${string}`;
export type PatientLanguage = 'en' | 'te';
export type DemoRole = 'patient';

export type PlanGeneration =
  | {
      status: 'ready';
      english: string;
      telugu: string;
      timetable: TimetableEntry[];
      pdf: string;
      carePlan?: BackendCarePlan;
    }
  | { status: 'failed'; message: string; flags?: string[] };

export interface DemoAccount {
  id: string;
  name: string;
  role: DemoRole;
  dataId: PatientDataId;
  language: PatientLanguage;
  age?: number;
  diagnosis?: string;
  generation?: PlanGeneration;
  isCreated?: boolean;
}

export const BUNDLED_PATIENT_ACCOUNTS: readonly DemoAccount[] = [
  {
    id: 'patient-a',
    name: 'Patient A',
    role: 'patient',
    dataId: 'patient-a',
    language: 'te',
  },
  {
    id: 'patient-b',
    name: 'Patient B',
    role: 'patient',
    dataId: 'patient-b',
    language: 'en',
  },
];

export function mergePatientAccounts(serverAccounts: readonly DemoAccount[]): DemoAccount[] {
  const merged = new Map(BUNDLED_PATIENT_ACCOUNTS.map((account) => [account.id, account]));
  for (const account of serverAccounts) {
    merged.set(account.id, account);
  }
  return [...merged.values()];
}

const REQUEST_TIMEOUT_MS = 15_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isTimetableEntry(item: unknown): item is TimetableEntry {
  if (
    !isRecord(item) ||
    !['medicine', 'dose', 'frequency', 'duration'].every((key) => typeof item[key] === 'string')
  ) {
    return false;
  }
  const slots = item.slots;
  const slotsValid =
    slots === null ||
    (isRecord(slots) &&
      ['morning', 'afternoon', 'night', 'asNeeded'].every((key) => typeof slots[key] === 'string'));
  const explicitTimesValid =
    item.explicitTimes === undefined ||
    (Array.isArray(item.explicitTimes) && item.explicitTimes.every((t) => typeof t === 'string'));
  const timingSourceValid =
    item.timingSource === undefined ||
    item.timingSource === 'explicit_clock' ||
    item.timingSource === 'explicit_period' ||
    item.timingSource === 'inferred' ||
    item.timingSource === 'as_needed' ||
    item.timingSource === 'unmapped';
  const datesValid =
    (item.startDate === undefined || item.startDate === null || typeof item.startDate === 'string') &&
    (item.endDate === undefined || item.endDate === null || typeof item.endDate === 'string');
  return slotsValid && explicitTimesValid && timingSourceValid && datesValid;
}

function isBackendCarePlan(value: unknown): value is BackendCarePlan {
  return isRecord(value) && !Array.isArray(value);
}

function isPlanGeneration(value: unknown): value is PlanGeneration {
  if (!isRecord(value)) return false;
  if (value.status === 'failed') {
    return typeof value.message === 'string' && (
      value.flags === undefined ||
      (Array.isArray(value.flags) && value.flags.every((flag) => typeof flag === 'string'))
    );
  }
  return value.status === 'ready' &&
    typeof value.english === 'string' &&
    !!value.english.trim() &&
    typeof value.telugu === 'string' &&
    /[\u0C00-\u0C7F]/.test(value.telugu) &&
    Array.isArray(value.timetable) &&
    value.timetable.every(isTimetableEntry) &&
    typeof value.pdf === 'string' &&
    /^data:application\/pdf;base64,JVBER[A-Za-z0-9+/=]+$/.test(value.pdf) &&
    (value.carePlan === undefined || value.carePlan === null || isBackendCarePlan(value.carePlan));
}

function isPatientDataId(value: unknown): value is PatientDataId {
  return typeof value === 'string' && (
    value === 'patient-a' ||
    value === 'patient-b' ||
    (value.startsWith('patient-created-') && value.length > 'patient-created-'.length)
  );
}

function parsePatientAccount(value: unknown): DemoAccount {
  if (
    !isRecord(value) ||
    typeof value.id !== 'string' ||
    !value.id.trim() ||
    typeof value.name !== 'string' ||
    !value.name.trim() ||
    value.role !== 'patient' ||
    !isPatientDataId(value.dataId) ||
    (value.language !== 'en' && value.language !== 'te') ||
    (value.age !== undefined && value.age !== null && (
      typeof value.age !== 'number' || !Number.isInteger(value.age) || value.age <= 0
    )) ||
    (value.diagnosis !== undefined && value.diagnosis !== null && typeof value.diagnosis !== 'string') ||
    (value.generation !== undefined && value.generation !== null && !isPlanGeneration(value.generation))
  ) {
    throw new Error('The patient account list contains an invalid account.');
  }

  return {
    id: value.id,
    name: value.name,
    role: 'patient',
    dataId: value.dataId,
    language: value.language,
    ...(typeof value.age === 'number' ? { age: value.age } : {}),
    ...(typeof value.diagnosis === 'string' ? { diagnosis: value.diagnosis } : {}),
    ...(isPlanGeneration(value.generation) ? { generation: value.generation } : {}),
    isCreated: value.dataId.startsWith('patient-created-'),
  };
}

export async function fetchPatientAccounts(): Promise<DemoAccount[]> {
  const base = process.env.EXPO_PUBLIC_MEDPLAIN_API_URL?.trim().replace(/\/+$/, '');
  if (!base || !/^https?:\/\/[^/?#]+$/.test(base)) {
    throw new Error('Set EXPO_PUBLIC_MEDPLAIN_API_URL to the demo server address.');
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const response = await fetch(`${base}/api/patients`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    if (!response.ok) {
      throw new Error(`The patient server returned HTTP ${response.status}.`);
    }

    const payload: unknown = await response.json();
    if (!isRecord(payload) || !Array.isArray(payload.patients)) {
      throw new Error('The patient server returned an invalid account list.');
    }
    const accounts = payload.patients.map(parsePatientAccount);
    if (new Set(accounts.map((account) => account.id)).size !== accounts.length) {
      throw new Error('The patient server returned duplicate account IDs.');
    }
    return accounts;
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error('The patient account request timed out. Check the demo server and retry.');
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}
