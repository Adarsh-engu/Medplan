import { createContext, useContext, useMemo, useState, type PropsWithChildren } from 'react';

import type { DemoAccount, PatientDataId } from '@/demoAccounts';
import type { LocalReviewRecord } from '@/types/carePlan';

interface SessionValue {
  currentUser: DemoAccount | null;
  signIn: (user: DemoAccount) => void;
  signOut: () => void;
  reviews: Partial<Record<PatientDataId, LocalReviewRecord>>;
  reviewPlan: (id: PatientDataId, record: LocalReviewRecord) => void;
}

const SessionContext = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: PropsWithChildren) {
  const [currentUser, setCurrentUser] = useState<DemoAccount | null>(null);
  const [reviews, setReviews] = useState<Partial<Record<PatientDataId, LocalReviewRecord>>>({});
  const value = useMemo<SessionValue>(
    () => ({
      currentUser,
      signIn: setCurrentUser,
      signOut: () => setCurrentUser(null),
      reviews,
      reviewPlan: (id, record) => setReviews((previous) => ({ ...previous, [id]: record })),
    }),
    [currentUser, reviews],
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
