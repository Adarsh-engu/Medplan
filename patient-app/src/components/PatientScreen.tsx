import { useEffect, useState, type PropsWithChildren } from 'react';
import {
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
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
    serverPlans,
    patientLanguages,
    setPatientLanguage,
    storageError,
    requestPatientPlan,
    generatingPatients,
  } = useSession();
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState('');
  const createdPatient = createdPatients.find((patient) => patient.id === currentPatientId);
  const staticBundle = currentPatientId && !createdPatient
    ? resolvePatientBundle(currentPatientId, [])
    : undefined;
  const currentPlan = currentPatientId
    ? serverPlans[currentPatientId] ?? createdPatient?.generation
    : undefined;
  const planHeld = createdPatient
    ? currentPlan?.status !== 'ready'
    : currentPlan
      ? currentPlan.status !== 'ready'
      : Boolean(staticBundle && !staticBundle.review.verified);
  const selectedLanguage = currentPatientId
    ? patientLanguages[currentPatientId] ??
      createdPatient?.language ??
      resolvePatientBundle(currentPatientId, createdPatients)?.language ??
      'en'
    : 'en';
  const refreshHeldPlan = async () => {
    const diagnosis = createdPatient?.diagnosis ?? staticBundle?.diagnosisSummary.text;
    const dischargeSummary = createdPatient?.dischargeSummary ?? staticBundle?.sourceText;
    if (!currentPatientId || !planHeld || !diagnosis || !dischargeSummary) return;
    setRefreshing(true);
    setRefreshError('');
    try {
      await requestPatientPlan(currentPatientId, {
        language: selectedLanguage,
        diagnosis,
        dischargeSummary,
      });
    } catch (error) {
      setRefreshError(`Could not check the plan status: ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={['top']}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={planHeld ? (
          <RefreshControl refreshing={refreshing} onRefresh={() => void refreshHeldPlan()} />
        ) : undefined}
      >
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
        {storageError ? <Text style={styles.storageError}>{storageError}</Text> : null}
        {refreshError ? <Text style={styles.storageError}>{refreshError}</Text> : null}
        {createdPatient && generatingPatients[createdPatient.id] ? <GenerationProgress /> : null}
        {createdPatient && !generatingPatients[createdPatient.id]
          && currentPlan?.status !== 'ready' ? (
          <Card>
            <SectionTitle>Plan held</SectionTitle>
            <Text style={textStyles.body}>
              {currentPlan?.status === 'failed'
                ? currentPlan.message
                : 'No verified plan has been returned by the server.'}
            </Text>
            {currentPlan?.status === 'failed'
              ? currentPlan.flags?.map((flag, index) => (
                <Text key={`${index}-${flag}`} style={textStyles.muted}>• {flag}</Text>
              )) : null}
            <Text style={textStyles.muted}>Pull down to check the plan status again.</Text>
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

/**
 * The server has not returned a verified plan, so no care artifacts are shown.
 */
export function PlanHeld({
  bundle,
  children,
}: PropsWithChildren<{ bundle: PatientBundle }>) {
  const { serverPlans } = useSession();
  const serverPlan = serverPlans[bundle.id];
  if (serverPlan?.status === 'ready' || (!serverPlan && bundle.review.verified)) {
    return null;
  }
  const flags = serverPlan?.status === 'failed'
    ? serverPlan.flags?.length ? serverPlan.flags : [serverPlan.message]
    : bundle.review.flags;

  return (
    <PatientScreen title="Plan held" subtitle="Not shown until the server returns a verified plan">
      <View style={styles.holdBand}>
        <View style={styles.holdHead}>
          <HoldMark />
          <Text style={styles.holdLabel}>Held by the server</Text>
        </View>
        <Text style={styles.holdHeadline}>This plan is not available yet.</Text>
        <Text style={textStyles.body}>
          The plan, timetable, fridge sheet, and read-aloud stay hidden until the server returns a
          verified plan. Pull down to check the plan status again.
        </Text>
      </View>
      {flags.length ? (
        <Card>
          <SectionTitle>Why it is held</SectionTitle>
          {flags.map((flag, index) => (
            <View key={`${index}-${flag}`} style={styles.flagRow}>
              <Text style={styles.flagNumber}>{String(index + 1).padStart(2, '0')}</Text>
              <Text style={textStyles.body}>{patientFlagText(flag)}</Text>
            </View>
          ))}
        </Card>
      ) : null}
      {children}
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
