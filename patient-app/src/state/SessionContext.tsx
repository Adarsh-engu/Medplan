import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PropsWithChildren,
} from 'react';

import type {
  CreatedPatientProfile,
  DemoAccount,
  NewPatientInput,
  PatientDataId,
  PatientLanguage,
} from '@/demoAccounts';
import { isPlanGeneration, requestPlan } from '@/planApi';
import type { LocalReviewRecord } from '@/types/carePlan';

const REVIEW_KEY_PREFIX = '@patient-app/review:';
const LANGUAGE_KEY_PREFIX = '@patient-app/language:';
const PATIENTS_STORAGE_KEY = '@patient-app/patients';

interface SessionValue {
  currentUser: DemoAccount | null;
  currentPatientId: PatientDataId | null;
  createdPatients: CreatedPatientProfile[];
  generatingPatients: Partial<Record<PatientDataId, boolean>>;
  generatePatient: (patient: CreatedPatientProfile) => Promise<void>;
  signIn: (user: DemoAccount) => void;
  signOut: () => void;
  reviews: Partial<Record<PatientDataId, LocalReviewRecord>>;
  patientLanguages: Partial<Record<PatientDataId, PatientLanguage>>;
  reviewPlan: (id: PatientDataId, record: LocalReviewRecord) => void;
  setPatientLanguage: (id: PatientDataId, language: PatientLanguage) => void;
  clearSavedReviews: () => void;
  createPatient: (input: NewPatientInput) => Promise<CreatedPatientProfile>;
  localDataLoaded: boolean;
  reviewStorageError: string | null;
}

const SessionContext = createContext<SessionValue | null>(null);

function isLocalReviewRecord(value: unknown): value is LocalReviewRecord {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const reviewer = Reflect.get(value, 'reviewer');
  const timestamp = Reflect.get(value, 'timestamp');
  const note = Reflect.get(value, 'note');
  return (
    typeof reviewer === 'string' &&
    reviewer.trim().length > 0 &&
    typeof timestamp === 'string' &&
    timestamp.trim().length > 0 &&
    typeof note === 'string' &&
    note.trim().length > 0
  );
}

function isPatientDataId(value: string): value is PatientDataId {
  return (
    value === 'patient-a' ||
    value === 'patient-b' ||
    (value.startsWith('patient-created-') && value.length > 'patient-created-'.length)
  );
}

function isCreatedPatientProfile(value: unknown): value is CreatedPatientProfile {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const id = Reflect.get(value, 'id');
  const name = Reflect.get(value, 'name');
  const age = Reflect.get(value, 'age');
  const language = Reflect.get(value, 'language');
  const diagnosis = Reflect.get(value, 'diagnosis');
  const dischargeSummary = Reflect.get(value, 'dischargeSummary');
  const generation = Reflect.get(value, 'generation');
  const legacySampleId = Reflect.get(value, 'samplePlanId');

  return (
    typeof id === 'string' &&
    id.startsWith('patient-created-') &&
    isPatientDataId(id) &&
    typeof name === 'string' &&
    name.trim().length > 0 &&
    typeof age === 'number' &&
    Number.isInteger(age) &&
    age > 0 &&
    age <= 130 &&
    (language === 'en' || language === 'te') &&
    typeof diagnosis === 'string' &&
    diagnosis.trim().length > 0 &&
    typeof dischargeSummary === 'string' &&
    dischargeSummary.trim().length > 0 &&
    (legacySampleId === 'patient-a' || legacySampleId === 'patient-b') &&
    (generation === undefined || isPlanGeneration(generation))
  );
}

function parseCreatedPatients(json: string): CreatedPatientProfile[] {
  const value: unknown = JSON.parse(json);
  if (!Array.isArray(value)) {
    throw new Error('Stored patient list must be an array.');
  }
  const patients: CreatedPatientProfile[] = [];
  for (const patient of value) {
    if (!isCreatedPatientProfile(patient)) {
      throw new Error('Stored patient has an invalid shape.');
    }
    if (patients.some((item) => item.id === patient.id)) {
      throw new Error(`Duplicate stored patient ID: ${patient.id}`);
    }
    patients.push(patient);
  }
  return patients;
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

export function SessionProvider({ children }: PropsWithChildren) {
  const [currentUser, setCurrentUser] = useState<DemoAccount | null>(null);
  const [currentPatientId, setCurrentPatientId] = useState<PatientDataId | null>(null);
  const [createdPatients, setCreatedPatients] = useState<CreatedPatientProfile[]>([]);
  const generatingIds = useRef(new Set<PatientDataId>());
  const [generatingPatients, setGeneratingPatients] = useState<
    Partial<Record<PatientDataId, boolean>>
  >({});
  const [reviews, setReviews] = useState<Partial<Record<PatientDataId, LocalReviewRecord>>>({});
  const [patientLanguages, setPatientLanguages] = useState<
    Partial<Record<PatientDataId, PatientLanguage>>
  >({});
  const [localDataLoaded, setLocalDataLoaded] = useState(false);
  const [reviewStorageError, setReviewStorageError] = useState<string | null>(null);
  const storageQueue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    let active = true;

    const loadLocalData = async () => {
      const errors: string[] = [];
      let loadedPatients: CreatedPatientProfile[] = [];
      const loadedReviews: Partial<Record<PatientDataId, LocalReviewRecord>> = {};
      const loadedLanguages: Partial<Record<PatientDataId, PatientLanguage>> = {};

      try {
        const savedPatients = await AsyncStorage.getItem(PATIENTS_STORAGE_KEY);
        if (savedPatients !== null) {
          loadedPatients = parseCreatedPatients(savedPatients);
        }
      } catch (error) {
        errors.push(`patients: ${errorMessage(error)}`);
      }

      try {
        const allKeys = await AsyncStorage.getAllKeys();
        const reviewKeys = allKeys.filter((key) => key.startsWith(REVIEW_KEY_PREFIX));
        const languageKeys = allKeys.filter((key) => key.startsWith(LANGUAGE_KEY_PREFIX));
        const savedReviews = reviewKeys.length ? await AsyncStorage.multiGet(reviewKeys) : [];
        const savedLanguages = languageKeys.length
          ? await AsyncStorage.multiGet(languageKeys)
          : [];
        for (const [key, json] of savedReviews) {
          if (json === null) {
            continue;
          }
          const idText = key.slice(REVIEW_KEY_PREFIX.length);
          if (!isPatientDataId(idText)) {
            errors.push(`Unexpected review key: ${key}`);
            continue;
          }
          try {
            const record: unknown = JSON.parse(json);
            if (!isLocalReviewRecord(record)) {
              throw new Error('Stored review has an invalid shape.');
            }
            loadedReviews[idText] = record;
          } catch (error) {
            errors.push(`${idText}: ${errorMessage(error)}`);
          }
        }
        for (const [key, language] of savedLanguages) {
          if (language === null) {
            continue;
          }
          const idText = key.slice(LANGUAGE_KEY_PREFIX.length);
          if (!isPatientDataId(idText)) {
            errors.push(`Unexpected language preference key: ${key}`);
          } else if (language !== 'en' && language !== 'te') {
            errors.push(`Invalid language preference for ${idText}.`);
          } else {
            loadedLanguages[idText] = language;
          }
        }
      } catch (error) {
        errors.push(`local preferences: ${errorMessage(error)}`);
      }

      if (active) {
        setCreatedPatients(loadedPatients);
        setReviews(loadedReviews);
        setPatientLanguages(loadedLanguages);
        setReviewStorageError(
          errors.length ? `Could not load saved data (${errors.join('; ')}).` : null,
        );
        setLocalDataLoaded(true);
      }
    };

    void loadLocalData();
    return () => {
      active = false;
    };
  }, []);

  const signIn = useCallback((user: DemoAccount) => {
    setCurrentUser(user);
    setCurrentPatientId(user.dataId);
  }, []);

  const signOut = useCallback(() => {
    setCurrentUser(null);
    setCurrentPatientId(null);
  }, []);

  const reviewPlan = useCallback(
    (id: PatientDataId, record: LocalReviewRecord) => {
      const updated = { ...reviews, [id]: record };
      setReviews(updated);
      storageQueue.current = storageQueue.current
        .catch(() => undefined)
        .then(() =>
          AsyncStorage.setItem(`${REVIEW_KEY_PREFIX}${id}`, JSON.stringify(record)),
        )
        .then(() => setReviewStorageError(null))
        .catch((error: unknown) => {
          setReviewStorageError(`Could not save this review: ${errorMessage(error)}`);
        });
    },
    [reviews],
  );

  const setPatientLanguage = useCallback(
    (id: PatientDataId, language: PatientLanguage) => {
      setPatientLanguages((previous) => ({ ...previous, [id]: language }));
      storageQueue.current = storageQueue.current
        .catch(() => undefined)
        .then(() =>
          AsyncStorage.setItem(`${LANGUAGE_KEY_PREFIX}${id}`, language),
        )
        .then(() => setReviewStorageError(null))
        .catch((error: unknown) => {
          setReviewStorageError(`Could not save this language choice: ${errorMessage(error)}`);
        });
    },
    [],
  );

  const clearSavedReviews = useCallback(() => {
    setReviews({});
    storageQueue.current = storageQueue.current
      .catch(() => undefined)
      .then(async () => {
        const keys = await AsyncStorage.getAllKeys();
        const reviewKeys = keys.filter((key) => key.startsWith(REVIEW_KEY_PREFIX));
        if (reviewKeys.length) {
          await AsyncStorage.multiRemove(reviewKeys);
        }
      })
      .then(() => setReviewStorageError(null))
      .catch((error: unknown) => {
        setReviewStorageError(`Could not clear saved reviews: ${errorMessage(error)}`);
      });
  }, []);

  const createPatient = useCallback(
    async (input: NewPatientInput) => {
      if (currentUser?.role !== 'clinician') {
        throw new Error('Only a clinician demo account can add a patient.');
      }
      const name = input.name.trim();
      const diagnosis = input.diagnosis.trim();
      const dischargeSummary = input.dischargeSummary.trim();
      if (
        !name ||
        !diagnosis ||
        !dischargeSummary ||
        !Number.isInteger(input.age) ||
        input.age <= 0 ||
        input.age > 130
      ) {
        throw new Error('Enter a name, valid age, diagnosis, and discharge summary.');
      }

      let id = `patient-created-${Date.now().toString(36)}` as const;
      let suffix = 1;
      while (createdPatients.some((patient) => patient.id === id)) {
        id = `patient-created-${Date.now().toString(36)}-${suffix}` as const;
        suffix += 1;
      }

      const patient: CreatedPatientProfile = {
        id,
        name,
        age: input.age,
        language: input.language,
        diagnosis,
        dischargeSummary,
        samplePlanId: 'patient-a', // Kept for compatibility; never displayed as this patient.
      };
      const updated = [...createdPatients, patient];
      setCreatedPatients(updated);
      setCurrentPatientId(patient.id);

      storageQueue.current = storageQueue.current
        .catch(() => undefined)
        .then(() => AsyncStorage.setItem(PATIENTS_STORAGE_KEY, JSON.stringify(updated)))
        .then(() => setReviewStorageError(null))
        .catch((error: unknown) => {
          setReviewStorageError(`Could not save this patient: ${errorMessage(error)}`);
        });
      await storageQueue.current;
      return patient;
    },
    [createdPatients, currentUser],
  );

  const generatePatient = useCallback(async (patient: CreatedPatientProfile) => {
    if (currentUser?.role !== 'clinician' || generatingIds.current.has(patient.id)) return;
    generatingIds.current.add(patient.id);
    setGeneratingPatients((previous) => ({ ...previous, [patient.id]: true }));
    try {
      const generation = await requestPlan(patient);
      setCreatedPatients((previous) => previous.map((item) =>
        item.id === patient.id ? { ...item, generation } : item,
      ));
      storageQueue.current = storageQueue.current.catch(() => undefined).then(async () => {
        const raw = await AsyncStorage.getItem(PATIENTS_STORAGE_KEY);
        const stored = raw ? parseCreatedPatients(raw) : [];
        if (!stored.some((item) => item.id === patient.id)) {
          throw new Error("The patient profile was not saved.");
        }
        await AsyncStorage.setItem(PATIENTS_STORAGE_KEY, JSON.stringify(stored.map((item) =>
          item.id === patient.id ? { ...item, generation } : item,
        )));
      }).catch((error: unknown) => {
        setReviewStorageError(`Could not save this plan on the device: ${errorMessage(error)}`);
      });
    } finally {
      generatingIds.current.delete(patient.id);
      setGeneratingPatients((previous) => ({ ...previous, [patient.id]: false }));
    }
  }, [currentUser]);

  const value = useMemo<SessionValue>(
    () => ({
      currentUser,
      currentPatientId,
      createdPatients,
      generatingPatients,
      generatePatient,
      signIn,
      signOut,
      reviews,
      patientLanguages,
      reviewPlan,
      setPatientLanguage,
      clearSavedReviews,
      createPatient,
      localDataLoaded,
      reviewStorageError,
    }),
    [
      clearSavedReviews,
      createPatient,
      currentPatientId,
      currentUser,
      patientLanguages,
      createdPatients,
      generatingPatients,
      generatePatient,
      localDataLoaded,
      reviewPlan,
      reviewStorageError,
      reviews,
      setPatientLanguage,
      signIn,
      signOut,
    ],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) {
    throw new Error('useSession must be used inside SessionProvider.');
  }
  return value;
}
