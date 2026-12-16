import { useMemo } from 'react';

import { resolvePatientBundle } from '@/data/plans';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage, PlanGeneration } from '@/demoAccounts';
import type { PatientBundle } from '@/types/carePlan';

function generatedBundle(
  id: PatientBundle['id'],
  language: PatientLanguage,
  diagnosis: string,
  sourceText: string,
  plan: Extract<PlanGeneration, { status: 'ready' }>,
): PatientBundle {
  return {
    id,
    language,
    review: { verified: true, flags: [], reviewer: null, timestamp: null },
    diagnosisSummary: { text: diagnosis, source_quote: '' },
    medications: [],
    warnings: [],
    followUps: [],
    lifestyleAdvice: [],
    instructions: [],
    diet: [],
    stopMedicines: [],
    woundCare: [],
    continuePreviousMedications: false,
    patientText: language === 'te' ? plan.telugu : plan.english,
    patientTextEn: plan.english,
    patientTextTe: plan.telugu,
    timetable: plan.timetable,
    sourceText,
    fridgePdf: plan.pdf,
    fridgeSheet: {
      title: 'Fridge sheet',
      diagnosis,
      medicines: plan.timetable,
      warnings: [],
      stopMedicines: [],
      followUps: [],
      continuePreviousMedications: false,
    },
  };
}

export function useCurrentPatientBundle() {
  const { currentPatientId, accounts } = useSession();
  return useMemo((): PatientBundle | undefined => {
    if (!currentPatientId) return undefined;
    const account = accounts.find((item) => item.dataId === currentPatientId);
    if (!account) return undefined;
    const base = resolvePatientBundle(currentPatientId);
    const plan = account.generation;
    if (plan?.status === 'ready') {
      return generatedBundle(
        currentPatientId,
        account.language,
        account.diagnosis ?? base?.diagnosisSummary.text ?? account.name,
        base?.sourceText ?? '',
        plan,
      );
    }
    if (base && plan?.status === 'failed') {
      return {
        ...base,
        review: {
          verified: false,
          flags: plan.flags?.length ? plan.flags : [plan.message],
          reviewer: null,
          timestamp: null,
        },
      };
    }
    return base;
  }, [accounts, currentPatientId]);
}

export function useCurrentPatientLanguage(): PatientLanguage {
  const { currentPatientId, accounts, patientLanguages } = useSession();
  if (!currentPatientId) {
    return 'en';
  }
  const savedLanguage = patientLanguages[currentPatientId];
  if (savedLanguage) {
    return savedLanguage;
  }
  return accounts.find((account) => account.dataId === currentPatientId)?.language
    ?? resolvePatientBundle(currentPatientId)?.language
    ?? 'en';
}
