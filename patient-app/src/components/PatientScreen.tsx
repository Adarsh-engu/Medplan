import { useEffect, useState, type PropsWithChildren } from 'react';
import { Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { resolvePatientBundle } from '@/data/plans';
import { useSession } from '@/state/SessionContext';
import { patientFlagText } from '@/patientCopy';
import { colors, fonts, label, sizes, space } from '@/theme';
import type { PatientBundle } from '@/types/carePlan';

export { colors };

interface PatientScreenProps extends PropsWithChildren {
  title: string;
  subtitle?: string;
  eyebrow?: string;
}

// The API does not stream stage events. This rotating label describes the workflow,
// not a server acknowledgement that a stage has completed.
const GENERATION_STAGES = [
  'Reading the summary', 'Grounding the plan', 'Translating', 'Checking against the source',
] as const;
const PROGRESS_INTERVAL_MS = 4_000;

function GenerationProgress() {
  const [stage, setStage] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => {
      setStage((old) => Math.min(old + 1, GENERATION_STAGES.length - 1));
    }, PROGRESS_INTERVAL_MS);
    return () => clearInterval(timer);
  }, []);
  return (
    <View style={styles.progress}>
      <Text style={styles.progressLabel}>RUN IN PROGRESS</Text>
      <Text accessibilityLiveRegion="polite" style={styles.progressText}>
        Step {stage + 1} of {GENERATION_STAGES.length}, estimated: {GENERATION_STAGES[stage]}.
      </Text>
      <Text style={styles.progressNote}>
        The server returns the whole plan at the end. This screen does not stream.
      </Text>
    </View>
  );
}

export function PatientScreen({ title, subtitle, eyebrow, children }: PatientScreenProps) {
  const {
    currentUser,
    currentPatientId,
    createdPatients,
    patientLanguages,
    setPatientLanguage,
    reviewStorageError,
    generatePatient,
    generatingPatients,
  } = useSession();
  const createdPatient = createdPatients.find((patient) => patient.id === currentPatientId);
  const selectedLanguage = currentPatientId
    ? patientLanguages[currentPatientId] ??
      createdPatient?.language ??
      resolvePatientBundle(currentPatientId, createdPatients)?.language ??
      'en'
    : 'en';

  return (
    <SafeAreaView style={styles.safeArea} edges={['top']}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.heading}>
          <Text style={styles.eyebrow}>
            {eyebrow ??
              (createdPatient
                ? `${createdPatient.name} · age ${createdPatient.age}`
                : currentUser?.name ?? 'Patient demo')}
          </Text>
          <Text style={styles.title}>{title}</Text>
          {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}
          {currentPatientId ? (
            <View style={styles.languageToggle}>
              {(['te', 'en'] as const).map((language) => (
                <Pressable
                  key={language}
                  accessibilityRole="button"
                  accessibilityState={{ selected: selectedLanguage === language }}
                  onPress={() => setPatientLanguage(currentPatientId, language)}
                  style={[
                    styles.languageOption,
                    selectedLanguage === language && styles.languageSelected,
                  ]}
                >
                  <Text
                    style={[
                      styles.languageText,
                      selectedLanguage === language && styles.languageTextSelected,
                    ]}
                  >
                    {language === 'te' ? 'తెలుగు' : 'English'}
                  </Text>
                </Pressable>
              ))}
            </View>
          ) : null}
        </View>
        {reviewStorageError ? <Text style={styles.storageError}>{reviewStorageError}</Text> : null}
        {createdPatient && generatingPatients[createdPatient.id] ? <GenerationProgress /> : null}
        {createdPatient && !generatingPatients[createdPatient.id]
          && createdPatient.generation?.status !== 'ready' ? (
          <Card>
            <SectionTitle>Plan not generated</SectionTitle>
            <Text style={textStyles.body}>
              {createdPatient.generation?.status === 'failed'
                ? createdPatient.generation.message : 'No verified plan has been returned.'}
            </Text>
            {createdPatient.generation?.status === 'failed' && currentUser?.role === 'clinician'
              ? createdPatient.generation.flags?.map((flag, index) => (
                <Text key={`${index}-${flag}`} style={textStyles.muted}>• {flag}</Text>
              )) : null}
            {currentUser?.role === 'clinician' ? (
              <Pressable accessibilityRole="button" onPress={() => void generatePatient(createdPatient)}>
                <Text style={textStyles.action}>
                  {createdPatient.generation ? 'Retry generation' : 'Generate plan'}
                </Text>
              </Pressable>
            ) : null}
          </Card>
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

/** The hold mark: a square with a bar, the same glyph the web page uses. */
export function HoldMark({ color = colors.hold }: { color?: string }) {
  return (
    <View style={[styles.mark, { borderColor: color }]}>
      <View style={[styles.markBar, { backgroundColor: color }]} />
    </View>
  );
}

export function CheckMark({ color = colors.accent }: { color?: string }) {
  return (
    <View style={[styles.mark, { borderColor: color }]}>
      <View style={[styles.markCheck, { borderColor: color }]} />
    </View>
  );
}

/**
 * What a patient sees when the plan has not been cleared: no plan text, no
 * timetable, nothing to read as guidance. It has to be unmistakable at a glance.
 */
export function ReviewPending({ bundle }: { bundle: PatientBundle }) {
  const { currentUser, reviews } = useSession();
  const review = reviews[bundle.id];
  if (bundle.review.verified || review || currentUser?.role !== 'patient') {
    return null;
  }

  return (
    <PatientScreen title="Plan held" subtitle="Not shown until a clinician signs it">
      <View style={styles.holdBand}>
        <View style={styles.holdHead}>
          <HoldMark />
          <Text style={styles.holdLabel}>Awaiting clinician review</Text>
        </View>
        <Text style={styles.holdHeadline}>Your care plan is written, but it is not cleared yet.</Text>
        <Text style={textStyles.body}>
          A clinician has to check this plan against your discharge summary and put their name on
          it. Until then it stays here and cannot be read out or downloaded.
        </Text>
      </View>
      <Card>
        <SectionTitle>What is being checked</SectionTitle>
        {bundle.review.flags.map((flag, index) => (
          <View key={flag} style={styles.flagRow}>
            <Text style={styles.flagNumber}>{String(index + 1).padStart(2, '0')}</Text>
            <Text style={textStyles.body}>{patientFlagText(flag)}</Text>
          </View>
        ))}
      </Card>
    </PatientScreen>
  );
}

export const textStyles = StyleSheet.create({
  body: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.reading,
    lineHeight: 26,
  },
  muted: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 21,
  },
  medicineName: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 19,
    lineHeight: 24,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  action: {
    color: colors.accent,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
    fontWeight: '600',
    paddingVertical: space.x1,
  },
});

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.paper,
  },
  content: {
    paddingHorizontal: space.x5,
    paddingTop: space.x4,
    paddingBottom: space.x7,
    gap: space.x4,
  },
  heading: {
    gap: space.x1,
    paddingBottom: space.x3,
    borderBottomWidth: 1,
    borderBottomColor: colors.rule,
  },
  eyebrow: {
    ...label,
    color: colors.accent,
    marginBottom: space.x1,
  },
  title: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.headline,
    lineHeight: 32,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    letterSpacing: -0.3,
  },
  subtitle: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 20,
  },
  card: {
    padding: space.x4,
    gap: space.x3,
    borderWidth: 1,
    borderColor: colors.rule,
    borderRadius: 2,
    backgroundColor: colors.surface,
  },
  sectionTitle: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 18,
    lineHeight: 23,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  storageError: {
    color: colors.hold,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 19,
  },
  languageToggle: {
    flexDirection: 'row',
    alignSelf: 'flex-start',
    marginTop: space.x3,
    borderWidth: 1,
    borderColor: colors.ruleStrong,
    borderRadius: 2,
    overflow: 'hidden',
  },
  languageOption: {
    minWidth: 84,
    alignItems: 'center',
    paddingHorizontal: space.x3,
    paddingVertical: space.x2,
    backgroundColor: colors.paper,
  },
  languageSelected: {
    backgroundColor: colors.accent,
  },
  languageText: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    fontWeight: '600',
  },
  languageTextSelected: {
    color: colors.onAccent,
  },
  mark: {
    width: 22,
    height: 22,
    borderWidth: 1.5,
    alignItems: 'center',
    justifyContent: 'center',
  },
  markBar: {
    width: 10,
    height: 2.4,
  },
  markCheck: {
    width: 9,
    height: 5,
    borderLeftWidth: 2,
    borderBottomWidth: 2,
    transform: [{ rotate: '-45deg' }],
    marginTop: -2,
  },
  holdBand: {
    gap: space.x3,
    padding: space.x4,
    borderWidth: 1,
    borderColor: colors.holdLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.hold,
    borderRadius: 2,
    backgroundColor: colors.holdSoft,
  },
  holdHead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.x2,
  },
  holdLabel: {
    ...label,
    color: colors.hold,
  },
  holdHeadline: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 19,
    lineHeight: 25,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  flagRow: {
    flexDirection: 'row',
    gap: space.x3,
    paddingTop: space.x2,
    borderTopWidth: 1,
    borderTopColor: colors.rule,
  },
  flagNumber: {
    color: colors.hold,
    fontFamily: fonts.mono,
    fontSize: sizes.micro,
    lineHeight: 24,
  },
  progress: {
    gap: space.x1,
    padding: space.x4,
    borderWidth: 1,
    borderColor: colors.pendingLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.pending,
    borderRadius: 2,
    backgroundColor: colors.pendingSoft,
  },
  progressLabel: {
    ...label,
    color: colors.pending,
  },
  progressText: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.reading,
    lineHeight: 24,
  },
  progressNote: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: 12,
    lineHeight: 18,
  },
});
