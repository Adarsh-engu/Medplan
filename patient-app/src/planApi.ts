import type { NewPatientInput } from '@/demoAccounts';
import type { TimetableEntry } from '@/types/carePlan';

export type PlanGeneration =
  | { status: 'ready'; english: string; telugu: string; timetable: TimetableEntry[]; pdf: string }
  | { status: 'failed'; message: string; flags?: string[] };

const TIMEOUT_MS = 85_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isTimetableEntry(item: unknown): item is TimetableEntry {
  if (!isRecord(item) || !['medicine', 'dose', 'frequency', 'duration'].every(
    (key) => typeof item[key] === 'string',
  )) return false;
  const slots = item.slots;
  return slots === null || (isRecord(slots) && ['morning', 'afternoon', 'night', 'asNeeded'].every(
    (key) => typeof slots[key] === 'string',
  ));
}

export function isPlanGeneration(value: unknown): value is PlanGeneration {
  if (!isRecord(value)) return false;
  if (value.status === 'failed') {
    return typeof value.message === 'string' && (value.flags === undefined || (
      Array.isArray(value.flags) && value.flags.every((flag) => typeof flag === 'string')
    ));
  }
  return value.status === 'ready' && typeof value.english === 'string' && !!value.english.trim()
    && typeof value.telugu === 'string' && /[\u0C00-\u0C7F]/.test(value.telugu)
    && Array.isArray(value.timetable) && value.timetable.every(isTimetableEntry)
    && typeof value.pdf === 'string' && /^data:application\/pdf;base64,JVBER[A-Za-z0-9+/=]+$/.test(value.pdf);
}

export async function requestPlan(
  input: Pick<NewPatientInput, 'language' | 'diagnosis' | 'dischargeSummary'>,
): Promise<PlanGeneration> {
  const base = process.env.EXPO_PUBLIC_MEDPLAIN_API_URL?.trim().replace(/\/+$/, '');
  if (!base || !/^https?:\/\/[^/?#]+$/.test(base)) {
    return { status: 'failed', message: 'Set EXPO_PUBLIC_MEDPLAIN_API_URL to the demo server address.' };
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(`${base}/api/plan`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        language: input.language,
        diagnosis: input.diagnosis,
        discharge_summary: input.dischargeSummary,
      }),
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`The plan server returned HTTP ${response.status}.`);
    const data: unknown = await response.json();
    if (!isRecord(data)) throw new Error('The plan server returned an invalid response.');
    if (data.faithfulness_status === 'flagged') {
      return {
        status: 'failed',
        message: 'The server flagged the plan and withheld its artifacts. No plan was generated for sharing.',
        flags: Array.isArray(data.flag_reasons)
          ? data.flag_reasons.filter((flag): flag is string => typeof flag === 'string')
          : [],
      };
    }
    const result = {
      status: 'ready', english: data.english_plan, telugu: data.telugu_plan,
      timetable: data.timetable, pdf: data.fridge_sheet,
    };
    if (data.faithfulness_status !== 'verified' || !isPlanGeneration(result)) {
      throw new Error('The server did not return a verified bilingual plan with all artifacts.');
    }
    return result;
  } catch (error) {
    return {
      status: 'failed',
      message: controller.signal.aborted
        ? 'Plan request timed out. Check the demo server and retry.'
        : error instanceof Error ? error.message : 'Could not connect to the demo server.',
    };
  } finally {
    clearTimeout(timeout);
  }
}
