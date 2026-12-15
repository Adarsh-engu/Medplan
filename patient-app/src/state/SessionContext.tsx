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

import type { DemoAccount, PatientDataId } from '@/demoAccounts';
import type { LocalReviewRecord } from '@/types/carePlan';

const REVIEW_KEY_PREFIX = '@patient-app/review:';
const PATIENT_DATA_IDS: readonly PatientDataId[] = ['patient-a', 'patient-b'];

interface SessionValue {
  currentUser: DemoAccount | null;
  signIn: (user: DemoAccount) => void;
  signOut: () => void;
  reviews: Partial<Record<PatientDataId, LocalReviewRecord>>;
  reviewPlan: (id: PatientDataId, record: LocalReviewRecord) => void;
  clearSavedReviews: () => void;
  reviewsLoaded: boolean;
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

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

export function SessionProvider({ children }: PropsWithChildren) {
  const [currentUser, setCurrentUser] = useState<DemoAccount | null>(null);
  const [reviews, setReviews] = useState<Partial<Record<PatientDataId, LocalReviewRecord>>>({});
  const [reviewsLoaded, setReviewsLoaded] = useState(false);
  const [reviewStorageError, setReviewStorageError] = useState<string | null>(null);
  const storageQueue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    let active = true;

    const loadReviews = async () => {
      try {
        const stored = await AsyncStorage.multiGet(
          PATIENT_DATA_IDS.map((id) => `${REVIEW_KEY_PREFIX}${id}`),
        );
        const loaded: Partial<Record<PatientDataId, LocalReviewRecord>> = {};
        const errors: string[] = [];

        for (const [key, json] of stored) {
          if (json === null) {
            continue;
          }
          const id = PATIENT_DATA_IDS.find(
            (patientId) => key === `${REVIEW_KEY_PREFIX}${patientId}`,
          );
          if (!id) {
            errors.push(`Unexpected review key: ${key}`);
            continue;
          }
          try {
            const record: unknown = JSON.parse(json);
            if (!isLocalReviewRecord(record)) {
              throw new Error('Stored review has an invalid shape.');
            }
            loaded[id] = record;
          } catch (error) {
            errors.push(`${id}: ${errorMessage(error)}`);
          }
        }

        if (active) {
          setReviews(loaded);
          setReviewStorageError(
            errors.length
              ? `Could not load saved reviews (${errors.join('; ')}).`
              : null,
          );
        }
      } catch (error) {
        if (active) {
          setReviewStorageError(`Could not load saved reviews: ${errorMessage(error)}`);
        }
      } finally {
        if (active) {
          setReviewsLoaded(true);
        }
      }
    };

    void loadReviews();
    return () => {
      active = false;
    };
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

  const clearSavedReviews = useCallback(() => {
    setReviews({});
    storageQueue.current = storageQueue.current
      .catch(() => undefined)
      .then(() =>
        AsyncStorage.multiRemove(
          PATIENT_DATA_IDS.map((id) => `${REVIEW_KEY_PREFIX}${id}`),
        ),
      )
      .then(() => setReviewStorageError(null))
      .catch((error: unknown) => {
        setReviewStorageError(`Could not clear saved reviews: ${errorMessage(error)}`);
      });
  }, []);

  const value = useMemo<SessionValue>(
    () => ({
      currentUser,
      signIn: setCurrentUser,
      signOut: () => setCurrentUser(null),
      reviews,
      reviewPlan,
      clearSavedReviews,
      reviewsLoaded,
      reviewStorageError,
    }),
    [clearSavedReviews, currentUser, reviewPlan, reviewStorageError, reviews, reviewsLoaded],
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
