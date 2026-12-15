import type { PatientDataId, PatientLanguage } from '@/demoAccounts';

export interface QuotedText {
  text: string;
  source_quote: string;
}

export interface Medication {
  name: string;
  dose: string | null;
  frequency: string | null;
  duration_days: number | null;
  duration_text: string | null;
  route: string | null;
  with_food: boolean | null;
  source_quote: string;
  plain_language_purpose?: string | null;
}

export interface FollowUp {
  instruction: string;
  when: string | null;
  source_quote: string;
}

export interface TimetableEntry {
  medicine: string;
  dose: string;
  frequency: string;
  duration: string;
  slots: {
    morning: string;
    afternoon: string;
    night: string;
    asNeeded: string;
  } | null;
}

export interface FridgeSheetData {
  title: string;
  diagnosis: string;
  medicines: TimetableEntry[];
  warnings: string[];
  stopMedicines: QuotedText[];
  followUps: FollowUp[];
  continuePreviousMedications: boolean;
}

export interface LocalReviewRecord {
  reviewer: string;
  timestamp: string;
  note: string;
}

export interface PatientBundle {
  id: PatientDataId;
  language: PatientLanguage;
  review: {
    verified: boolean;
    flags: string[];
    reviewer: string | null;
    timestamp: string | null;
  };
  diagnosisSummary: QuotedText;
  medications: Medication[];
  warnings: QuotedText[];
  followUps: FollowUp[];
  lifestyleAdvice: QuotedText[];
  instructions: QuotedText[];
  diet: QuotedText[];
  stopMedicines: QuotedText[];
  woundCare: QuotedText[];
  continuePreviousMedications: boolean;
  patientText: string;
  patientTextEn?: string;
  patientTextTe?: string;
  timetable: TimetableEntry[];
  fridgeSheet: FridgeSheetData;
  sourceText: string;
  fridgePdf: string | null;
}
