import patientA from './patient-a.json';
import patientB from './patient-b.json';
import type { BundledPatientDataId, PatientDataId } from '@/demoAccounts';
import type { PatientBundle } from '@/types/carePlan';

const bundles: Record<BundledPatientDataId, PatientBundle> = {
  'patient-a': { ...patientA, id: 'patient-a', language: 'te' },
  'patient-b': { ...patientB, id: 'patient-b', language: 'en' },
};

export function resolvePatientBundle(id: PatientDataId): PatientBundle | undefined {
  if (id === 'patient-a' || id === 'patient-b') {
    return bundles[id];
  }
  return undefined;
}

export default bundles;
