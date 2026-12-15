import { useMemo } from 'react';

import { resolvePatientBundle } from '@/data/plans';
import { useSession } from '@/state/SessionContext';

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
