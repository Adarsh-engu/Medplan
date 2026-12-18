import { useMemo } from 'react';

import { resolvePatientBundleForAccount } from '@/carePlanBundle';
import { resolvePatientBundle } from '@/data/plans';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage } from '@/demoAccounts';
import type { PatientBundle } from '@/types/carePlan';

export function useCurrentPatientBundle(): PatientBundle | undefined {
  const { currentPatientId, accounts } = useSession();
  return useMemo(() => {
    const base = currentPatientId ? resolvePatientBundle(currentPatientId) : undefined;
    return resolvePatientBundleForAccount(currentPatientId, accounts, base);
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
