import type { PlanGeneration } from '@/planApi';

export type DemoRole = 'clinician' | 'patient';
export type BundledPatientDataId = 'patient-a' | 'patient-b';
export type PatientDataId = BundledPatientDataId | `patient-created-${string}`;
export type PatientLanguage = 'en' | 'te';

export interface DemoAccount {
  id: string;
  name: string;
  role: DemoRole;
  dataId: PatientDataId;
  language: PatientLanguage;
  age?: number;
  isCreated?: boolean;
}

export interface NewPatientInput {
  name: string;
  age: number;
  language: PatientLanguage;
  diagnosis: string;
  dischargeSummary: string;
}

export interface CreatedPatientProfile extends NewPatientInput {
  id: PatientDataId;
  // Legacy field for the locally generated bundle loader; never used for generation.
  samplePlanId: BundledPatientDataId;
  generation?: PlanGeneration;
}

export const demoAccounts: DemoAccount[] = [
  {
    id: 'clinician-a',
    name: 'Clinician 1 · Telugu demo',
    role: 'clinician',
    dataId: 'patient-a',
    language: 'te',
  },
  {
    id: 'clinician-b',
    name: 'Clinician 2 · English demo',
    role: 'clinician',
    dataId: 'patient-b',
    language: 'en',
  },
  {
    id: 'patient-a',
    name: 'Patient A · తెలుగు',
    role: 'patient',
    dataId: 'patient-a',
    language: 'te',
  },
  {
    id: 'patient-b',
    name: 'Patient B · English',
    role: 'patient',
    dataId: 'patient-b',
    language: 'en',
  },
];
