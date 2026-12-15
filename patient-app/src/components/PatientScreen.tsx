import type { PropsWithChildren } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useSession } from '@/state/SessionContext';
import type { PatientBundle } from '@/types/carePlan';

export const colors = {
  background: '#F6F8F7',
  surface: '#FFFFFF',
  ink: '#1C2B27',
  muted: '#64736D',
  accent: '#276B57',
  border: '#DDE5E1',
  warning: '#9A4F18',
};

interface PatientScreenProps extends PropsWithChildren {
  title: string;
  subtitle?: string;
}

export function PatientScreen({ title, subtitle, children }: PatientScreenProps) {
  const { currentUser, currentPatientId, createdPatients, reviewStorageError } = useSession();
  const createdPatient = createdPatients.find((patient) => patient.id === currentPatientId);

  return (
    <SafeAreaView style={styles.safeArea} edges={['top']}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.heading}>
          <Text style={styles.eyebrow}>
            {createdPatient
              ? `${createdPatient.name} · age ${createdPatient.age}`
              : currentUser?.name ?? 'Patient demo'}
          </Text>
          <Text style={styles.title}>{title}</Text>
          {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}
        </View>
        {reviewStorageError ? <Text style={styles.storageError}>{reviewStorageError}</Text> : null}
        {createdPatient ? (
          <View style={styles.sampleNotice}>
            <Text style={styles.sampleNoticeText}>
              sample plan, generation not wired yet.
            </Text>
          </View>
        ) : null}
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function Card({ children }: PropsWithChildren) {
  return <View style={styles.card}>{children}</View>;
}

export function SectionTitle({ children }: PropsWithChildren) {
  return <Text style={styles.sectionTitle}>{children}</Text>;
}

export function ReviewPending({ bundle }: { bundle: PatientBundle }) {
  const { currentUser, reviews } = useSession();
  const review = reviews[bundle.id];
  if (bundle.review.verified || review || currentUser?.role !== 'patient') {
    return null;
  }

  return (
    <PatientScreen title="Plan awaiting review">
      <Card>
        <SectionTitle>Not ready to share</SectionTitle>
        <Text style={textStyles.body}>
          A clinician must review this demo plan before it is shown as patient guidance.
        </Text>
        {bundle.review.flags.map((flag) => (
          <Text key={flag} style={textStyles.muted}>
            • {flag}
          </Text>
        ))}
      </Card>
    </PatientScreen>
  );
}

export const textStyles = StyleSheet.create({
  body: {
    color: colors.ink,
    fontSize: 16,
    lineHeight: 24,
  },
  muted: {
    color: colors.muted,
    fontSize: 14,
    lineHeight: 21,
  },
  medicineName: {
    color: colors.ink,
    fontSize: 17,
    fontWeight: '600',
  },
});

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.background,
  },
  content: {
    padding: 20,
    paddingBottom: 36,
    gap: 16,
  },
  heading: {
    gap: 5,
    marginBottom: 4,
  },
  eyebrow: {
    color: colors.accent,
    fontSize: 13,
    fontWeight: '600',
  },
  title: {
    color: colors.ink,
    fontSize: 28,
    fontWeight: '700',
  },
  subtitle: {
    color: colors.muted,
    fontSize: 15,
    lineHeight: 22,
  },
  card: {
    padding: 16,
    gap: 12,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  sectionTitle: {
    color: colors.ink,
    fontSize: 18,
    fontWeight: '700',
  },
  storageError: {
    color: '#A33131',
    fontSize: 13,
    lineHeight: 19,
  },
  sampleNotice: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
    backgroundColor: '#FFF4D6',
  },
  sampleNoticeText: {
    color: '#765111',
    fontSize: 13,
    fontWeight: '600',
  },
});
