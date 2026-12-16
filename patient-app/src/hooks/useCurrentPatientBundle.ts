import { useMemo } from 'react';

import { resolvePatientBundle } from '@/data/plans';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage } from '@/demoAccounts';
import type { PatientBundle } from '@/types/carePlan';

export function useCurrentPatientBundle() {
  const { currentPatientId, createdPatients } = useSession();
  return useMemo((): PatientBundle | undefined => {
    if (!currentPatientId) return undefined;
    const patient = createdPatients.find((item) => item.id === currentPatientId);
    if (!patient) {
      return currentPatientId === 'patient-a' || currentPatientId === 'patient-b'
        ? resolvePatientBundle(currentPatientId, []) : undefined;
    }
    const plan = patient.generation;
    if (plan?.status !== 'ready') return undefined;
    return {
      id: patient.id, language: patient.language,
      review: { verified: true, flags: [], reviewer: null, timestamp: null },
      diagnosisSummary: { text: patient.diagnosis, source_quote: '' },
      medications: [], warnings: [], followUps: [], lifestyleAdvice: [], instructions: [],
      diet: [], stopMedicines: [], woundCare: [], continuePreviousMedications: false,
      patientText: patient.language === 'te' ? plan.telugu : plan.english,
      patientTextEn: plan.english, patientTextTe: plan.telugu,
      timetable: plan.timetable, sourceText: patient.dischargeSummary, fridgePdf: plan.pdf,
      fridgeSheet: {
        title: 'Fridge sheet', diagnosis: patient.diagnosis, medicines: plan.timetable,
        warnings: [], stopMedicines: [], followUps: [], continuePreviousMedications: false,
      },
    };
  }, [createdPatients, currentPatientId]);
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
