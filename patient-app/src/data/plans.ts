import patientA from './patient-a.json';
import patientB from './patient-b.json';
import type {
  BundledPatientDataId,
  CreatedPatientProfile,
  PatientDataId,
} from '@/demoAccounts';
import type { PatientBundle } from '@/types/carePlan';

const bundles: Record<BundledPatientDataId, PatientBundle> = {
  'patient-a': { ...patientA, id: 'patient-a', language: 'te' },
  'patient-b': { ...patientB, id: 'patient-b', language: 'en' },
};

export function resolvePatientBundle(
  id: PatientDataId,
  createdPatients: CreatedPatientProfile[],
): PatientBundle | undefined {
  if (id === 'patient-a' || id === 'patient-b') {
    return bundles[id];
  }
  const patient = createdPatients.find((item) => item.id === id);
  return patient ? { ...bundles[patient.samplePlanId], id } : undefined;
}

export default bundles;
