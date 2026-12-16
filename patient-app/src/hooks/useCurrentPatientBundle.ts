import { useMemo } from 'react';

import { resolvePatientBundle } from '@/data/plans';
import type { PlanGeneration } from '@/planApi';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage } from '@/demoAccounts';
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
  const { currentPatientId, createdPatients, serverPlans } = useSession();
  return useMemo((): PatientBundle | undefined => {
    if (!currentPatientId) return undefined;
    const patient = createdPatients.find((item) => item.id === currentPatientId);
    const plan = serverPlans[currentPatientId] ?? patient?.generation;
    if (plan?.status === 'ready') {
      const base = patient
        ? undefined
        : resolvePatientBundle(currentPatientId, []);
      return generatedBundle(
        currentPatientId,
        patient?.language ?? base?.language ?? 'en',
        patient?.diagnosis ?? base?.diagnosisSummary.text ?? '',
        patient?.dischargeSummary ?? base?.sourceText ?? '',
        plan,
      );
    }
    if (!patient) {
      const base = currentPatientId === 'patient-a' || currentPatientId === 'patient-b'
        ? resolvePatientBundle(currentPatientId, [])
        : undefined;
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
    }
    return undefined;
  }, [createdPatients, currentPatientId, serverPlans]);
}

export function useCurrentPatientLanguage(): PatientLanguage {
  const { currentPatientId, createdPatients, patientLanguages } = useSession();
  if (!currentPatientId) {
    return 'en';
  }
  const savedLanguage = patientLanguages[currentPatientId];
  if (savedLanguage) {
    return savedLanguage;
  }
  const createdPatient = createdPatients.find((patient) => patient.id === currentPatientId);
  if (createdPatient) {
    return createdPatient.language;
  }
  return resolvePatientBundle(currentPatientId, [])?.language ?? 'en';
}
