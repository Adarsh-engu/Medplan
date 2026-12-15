export type DemoRole = 'clinician' | 'patient';
export type PatientDataId = 'patient-a' | 'patient-b';
export type PatientLanguage = 'en' | 'te';

export interface DemoAccount {
  id: string;
  name: string;
  role: DemoRole;
  dataId: PatientDataId;
  language: PatientLanguage;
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
