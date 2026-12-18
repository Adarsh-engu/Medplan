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

import { refreshAccountsState } from '@/carePlanBundle';
import {
  BUNDLED_PATIENT_ACCOUNTS,
  fetchPatientAccounts,
  mergePatientAccounts,
  type DemoAccount,
  type PatientDataId,
  type PatientLanguage,
} from '@/demoAccounts';

const LANGUAGE_KEY_PREFIX = '@patient-app/language:';

interface SessionValue {
  currentUser: DemoAccount | null;
  currentPatientId: PatientDataId | null;
  accounts: DemoAccount[];
  accountsLoading: boolean;
  accountsLoaded: boolean;
  accountsError: string | null;
  refreshAccounts: () => Promise<void>;
  signIn: (user: DemoAccount) => void;
  signOut: () => void;
  patientLanguages: Partial<Record<PatientDataId, PatientLanguage>>;
  setPatientLanguage: (id: PatientDataId, language: PatientLanguage) => void;
  localDataLoaded: boolean;
  storageError: string | null;
}

const SessionContext = createContext<SessionValue | null>(null);

function isPatientDataId(value: string): value is PatientDataId {
  return (
    value === 'patient-a' ||
    value === 'patient-b' ||
    (value.startsWith('patient-created-') && value.length > 'patient-created-'.length)
  );
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

export function SessionProvider({ children }: PropsWithChildren) {
  const [currentUser, setCurrentUser] = useState<DemoAccount | null>(null);
  const [currentPatientId, setCurrentPatientId] = useState<PatientDataId | null>(null);
  const [accounts, setAccounts] = useState<DemoAccount[]>(() =>
    mergePatientAccounts(BUNDLED_PATIENT_ACCOUNTS),
  );
  const [accountsLoading, setAccountsLoading] = useState(false);
  const [accountsLoaded, setAccountsLoaded] = useState(false);
  const [accountsError, setAccountsError] = useState<string | null>(null);
  const [patientLanguages, setPatientLanguages] = useState<
    Partial<Record<PatientDataId, PatientLanguage>>
  >({});
  const [localDataLoaded, setLocalDataLoaded] = useState(false);
  const [storageError, setStorageError] = useState<string | null>(null);
  const accountRequest = useRef<Promise<void> | null>(null);
  const storageQueue = useRef<Promise<void>>(Promise.resolve());
  const accountsRef = useRef<DemoAccount[]>(accounts);
  const currentPatientIdRef = useRef<PatientDataId | null>(currentPatientId);

  useEffect(() => {
    accountsRef.current = accounts;
  }, [accounts]);

  useEffect(() => {
    currentPatientIdRef.current = currentPatientId;
  }, [currentPatientId]);

  useEffect(() => {
    let active = true;

    const loadLocalPreferences = async () => {
      try {
        const allKeys = await AsyncStorage.getAllKeys();
        const languageKeys = allKeys.filter((key) => key.startsWith(LANGUAGE_KEY_PREFIX));
        const savedLanguages = languageKeys.length
          ? await AsyncStorage.multiGet(languageKeys)
          : [];
        const loadedLanguages: Partial<Record<PatientDataId, PatientLanguage>> = {};
        const errors: string[] = [];

        for (const [key, language] of savedLanguages) {
          if (language === null) continue;
          const idText = key.slice(LANGUAGE_KEY_PREFIX.length);
          if (!isPatientDataId(idText)) {
            errors.push(`Unexpected language preference key: ${key}`);
          } else if (language !== 'en' && language !== 'te') {
            errors.push(`Invalid language preference for ${idText}.`);
          } else {
            loadedLanguages[idText] = language;
          }
        }

        if (active) {
          setPatientLanguages(loadedLanguages);
          setStorageError(errors.length ? errors.join('; ') : null);
        }
      } catch (error) {
        if (active) {
          setStorageError(`Could not load saved language choices: ${errorMessage(error)}`);
        }
      } finally {
        if (active) setLocalDataLoaded(true);
      }
    };

    void loadLocalPreferences();
    return () => {
      active = false;
    };
  }, []);

  const refreshAccounts = useCallback(() => {
    if (accountRequest.current) return accountRequest.current;
    setAccountsLoading(true);
    setAccountsError(null);
    const request = refreshAccountsState(
      accountsRef.current,
      currentPatientIdRef.current,
      fetchPatientAccounts,
      mergePatientAccounts,
    )
      .then((outcome) => {
        setAccounts(outcome.accounts);
        if (outcome.error === null && outcome.refreshedCurrentUser) {
          setCurrentUser(outcome.refreshedCurrentUser);
        }
        setAccountsError(outcome.error);
        setAccountsLoaded(true);
      })
      .finally(() => {
        setAccountsLoading(false);
        accountRequest.current = null;
      });
    accountRequest.current = request;
    return request;
  }, []);

  const signIn = useCallback((user: DemoAccount) => {
    setCurrentUser(user);
    setCurrentPatientId(user.dataId);
  }, []);

  const signOut = useCallback(() => {
    setCurrentUser(null);
    setCurrentPatientId(null);
  }, []);

  const setPatientLanguage = useCallback(
    (id: PatientDataId, language: PatientLanguage) => {
      setPatientLanguages((previous) => ({ ...previous, [id]: language }));
      storageQueue.current = storageQueue.current
        .catch(() => undefined)
        .then(() => AsyncStorage.setItem(`${LANGUAGE_KEY_PREFIX}${id}`, language))
        .then(() => setStorageError(null))
        .catch((error: unknown) => {
          setStorageError(`Could not save this language choice: ${errorMessage(error)}`);
        });
    },
    [],
  );

  const value = useMemo<SessionValue>(
    () => ({
      currentUser,
      currentPatientId,
      accounts,
      accountsLoading,
      accountsLoaded,
      accountsError,
      refreshAccounts,
      signIn,
      signOut,
      patientLanguages,
      setPatientLanguage,
      localDataLoaded,
      storageError,
    }),
    [
      accounts,
      accountsError,
      accountsLoaded,
      accountsLoading,
      currentPatientId,
      currentUser,
      localDataLoaded,
      patientLanguages,
      refreshAccounts,
      setPatientLanguage,
      signIn,
      signOut,
      storageError,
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
