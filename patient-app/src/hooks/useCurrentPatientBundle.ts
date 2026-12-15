import { useMemo } from 'react';

import { resolvePatientBundle } from '@/data/plans';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage } from '@/demoAccounts';

export function useCurrentPatientBundle() {
  const { currentPatientId, createdPatients } = useSession();
  return useMemo(
    () =>
      currentPatientId
        ? resolvePatientBundle(currentPatientId, createdPatients)
        : undefined,
    [createdPatients, currentPatientId],
  );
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
  return resolvePatientBundle(currentPatientId, createdPatients)?.language ?? 'en';
}
