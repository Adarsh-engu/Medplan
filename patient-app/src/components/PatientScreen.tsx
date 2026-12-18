import { router } from 'expo-router';
import { useState, type PropsWithChildren } from 'react';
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
import { useCurrentPatientLanguage } from '@/hooks/useCurrentPatientBundle';
import { patientFlagText } from '@/patientCopy';
import { useSession } from '@/state/SessionContext';
import { cardShadow, colors, fonts, label, radius, sizes, space } from '@/theme';
import type { PatientLanguage } from '@/demoAccounts';
import type { PatientBundle } from '@/types/carePlan';

export { colors };

interface PatientScreenProps extends PropsWithChildren {
  title: string;
  subtitle?: string;
  eyebrow?: string;
}

export function PatientScreen({ title, subtitle, eyebrow, children }: PatientScreenProps) {
  const {
    currentUser,
    currentPatientId,
    accounts,
    patientLanguages,
    setPatientLanguage,
    accountsError,
    refreshAccounts,
    storageError,
    signOut,
  } = useSession();
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState('');
  const account = accounts.find((patient) => patient.dataId === currentPatientId);
  const staticBundle = currentPatientId ? resolvePatientBundle(currentPatientId) : undefined;
  const planHeld = account
    ? account.generation
      ? account.generation.status !== 'ready'
      : staticBundle
        ? !staticBundle.review.verified
        : true
    : false;
  const selectedLanguage = currentPatientId
    ? patientLanguages[currentPatientId] ??
      account?.language ??
      staticBundle?.language ??
      'en'
    : 'en';
  const refreshHeldPlan = async () => {
    if (!planHeld) return;
    setRefreshing(true);
    setRefreshError('');
    try {
      await refreshAccounts();
    } catch (error) {
      setRefreshError(`Could not check the plan status: ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setRefreshing(false);
    }
  };
  const switchAccount = () => {
    signOut();
    router.replace('/login');
  };

  return (
    <SafeAreaView style={styles.safeArea} edges={['top']}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={planHeld ? (
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void refreshHeldPlan()}
            tintColor={colors.accent}
            colors={[colors.accent]}
          />
        ) : undefined}
      >
        <View style={styles.masthead}>
          <View style={styles.brand}>
            <View style={styles.brandMark} />
            <Text style={styles.wordmark}>medplain</Text>
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Switch account"
            onPress={switchAccount}
            style={({ pressed }) => [styles.switchButton, pressed && styles.switchPressed]}
          >
            <Text style={[styles.switchText, selectedLanguage === 'te' && styles.switchTextTe]}>
              {selectedLanguage === 'te' ? 'ఖాతా మార్చు' : 'Switch account'}
            </Text>
          </Pressable>
        </View>

        <View style={styles.heading}>
          <Text style={styles.eyebrow}>
            {eyebrow ?? account?.name ?? currentUser?.name ?? 'Patient demo'}
          </Text>
          <Text style={[styles.title, hasTelugu(title) && styles.titleTe]}>{title}</Text>
          {subtitle ? (
            <Text style={[styles.subtitle, hasTelugu(subtitle) && styles.subtitleTe]}>{subtitle}</Text>
          ) : null}
          {currentPatientId ? (
            <LanguageToggle
              selected={selectedLanguage}
              onSelect={(language) => setPatientLanguage(currentPatientId, language)}
            />
          ) : null}
        </View>
        {storageError ? <AlertBanner>{storageError}</AlertBanner> : null}
        {accountsError ? <AlertBanner>{accountsError}</AlertBanner> : null}
        {refreshError ? <AlertBanner>{refreshError}</AlertBanner> : null}
        {account && planHeld && !staticBundle ? (
          <View style={styles.holdBand}>
            <View style={styles.holdHead}>
              <HoldMark />
              <Text style={[styles.holdLabel, selectedLanguage === 'te' && styles.holdLabelTe]}>
                {selectedLanguage === 'te' ? 'ప్రణాళిక నిలిపివేయబడింది' : 'Plan held'}
              </Text>
            </View>
            <Text style={selectedLanguage === 'te' && account.generation?.status !== 'failed' ? textStyles.bodyTe : textStyles.body}>
              {account.generation?.status === 'failed'
                ? account.generation.message
                : selectedLanguage === 'te'
                  ? 'సర్వర్ ధృవీకరించిన ప్రణాళిక ఇంకా రాలేదు.'
                  : 'No verified plan has been returned by the server.'}
            </Text>
            {account.generation?.status === 'failed'
              ? account.generation.flags?.map((flag, index) => (
                <Text key={`${index}-${flag}`} style={textStyles.muted}>• {flag}</Text>
              )) : null}
            <Text style={selectedLanguage === 'te' ? styles.mutedTe : textStyles.muted}>
              {selectedLanguage === 'te'
                ? 'స్థితి మళ్లీ చూడటానికి కిందికి లాగండి.'
                : 'Pull down to check the plan status again.'}
            </Text>
          </View>
        ) : null}
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function LanguageToggle({
  selected,
  onSelect,
}: {
  selected: PatientLanguage;
  onSelect: (language: PatientLanguage) => void;
}) {
  return (
    <View style={styles.languageToggle} accessibilityRole="tablist">
      {(['en', 'te'] as const).map((language) => {
        const active = selected === language;
        return (
          <Pressable
            key={language}
            accessibilityRole="button"
            accessibilityLabel={language === 'te' ? 'Telugu' : 'English'}
            accessibilityState={{ selected: active }}
            onPress={() => onSelect(language)}
            style={[styles.languageOption, active && styles.languageSelected]}
          >
            <Text style={[styles.languageText, active && styles.languageTextSelected]}>
              {language === 'te' ? 'తెలుగు' : 'English'}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function AlertBanner({ children }: PropsWithChildren) {
  return (
    <View style={styles.alertBanner}>
      <Text style={styles.storageError}>{children}</Text>
    </View>
  );
}

export function Card({
  children,
  tone = 'default',
}: PropsWithChildren<{ tone?: 'default' | 'warning' | 'notice' | 'accent' }>) {
  return <View style={[styles.card, tone === 'warning' && styles.cardWarning, tone === 'notice' && styles.cardNotice, tone === 'accent' && styles.cardAccent]}>{children}</View>;
}

export function SectionTitle({ children, script }: PropsWithChildren<{ script?: 'te' }>) {
  return <Text style={[styles.sectionTitle, script === 'te' && styles.sectionTitleTe]}>{children}</Text>;
}

export function Eyebrow({
  children,
  tone = 'muted',
  script,
}: PropsWithChildren<{ tone?: 'muted' | 'accent' | 'alert' | 'pending'; script?: 'te' }>) {
  return (
    <Text
      style={[
        styles.sectionEyebrow,
        script === 'te' && styles.scriptTe,
        tone === 'accent' && { color: colors.accent },
        tone === 'alert' && { color: colors.hold },
        tone === 'pending' && { color: colors.pending },
      ]}
    >
      {children}
    </Text>
  );
}

/** The hold mark: a square with a bar, the same glyph the web page uses. */
export function HoldMark({ color = colors.hold }: { color?: string }) {
  return (
    <View style={[styles.mark, { borderColor: color }]}>
      <View style={[styles.markBar, { backgroundColor: color }]} />
    </View>
  );
}

export function VerifiedMark() {
  return <View style={styles.verifiedDot} accessibilityElementsHidden />;
}

export function PrimaryButton({
  label,
  onPress,
  disabled,
  tone = 'primary',
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  tone?: 'primary' | 'quiet';
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        tone === 'quiet' ? styles.buttonQuiet : styles.buttonPrimary,
        disabled && styles.buttonDisabled,
        pressed && !disabled && styles.buttonPressed,
      ]}
    >
      <Text
        style={[
          styles.buttonText,
          tone === 'quiet' && styles.buttonTextQuiet,
          disabled && styles.buttonTextDisabled,
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

/**
 * The server has not returned a verified plan, so no care artifacts are shown.
 */
export function PlanHeld({
  bundle,
  children,
}: PropsWithChildren<{ bundle: PatientBundle }>) {
  const language = useCurrentPatientLanguage();
  if (bundle.review.verified) return null;
  const flags = bundle.review.flags;
  const telugu = language === 'te';

  return (
    <PatientScreen
      title={telugu ? 'ప్రణాళిక ఇంకా లేదు' : 'Plan held'}
      subtitle={
        telugu
          ? 'సర్వర్ ధృవీకరించిన ప్రణాళిక వచ్చే వరకు చూపించము'
          : 'Not shown until the server returns a verified plan'
      }
    >
      <View style={styles.holdBand}>
        <View style={styles.holdHead}>
          <HoldMark />
          <Text style={[styles.holdLabel, telugu && styles.holdLabelTe]}>
            {telugu ? 'సర్వర్ నిలిపివేసింది' : 'Held by the server'}
          </Text>
        </View>
        <Text style={[styles.holdHeadline, telugu && styles.holdHeadlineTe]}>
          {telugu ? 'ఈ ప్రణాళిక ఇంకా అందుబాటులో లేదు.' : 'This plan is not available yet.'}
        </Text>
        <Text style={telugu ? textStyles.bodyTe : textStyles.body}>
          {telugu
            ? 'ప్రణాళిక, మందుల సమయాలు, ఫ్రిజ్ షీట్, వాయిస్ — ఇవి ధృవీకరించిన ప్రణాళిక వచ్చే వరకు దాచబడతాయి. స్థితి చూడటానికి కిందికి లాగండి.'
            : 'The plan, timetable, fridge sheet, and read-aloud stay hidden until the server returns a verified plan. Pull down to check the plan status again.'}
        </Text>
      </View>
      {flags.length ? (
        <Card>
          <SectionTitle script={telugu ? 'te' : undefined}>
            {telugu ? 'ఎందుకు నిలిపివేయబడింది' : 'Why it is held'}
          </SectionTitle>
          {telugu ? (
            <Text style={styles.mutedTe}>ఈ కారణాలు ఇంగ్లీషులో చూపించబడ్డాయి.</Text>
          ) : null}
          {flags.map((flag, index) => (
            <View key={`${index}-${flag}`} style={styles.flagRow}>
              <Text style={styles.flagNumber}>{String(index + 1).padStart(2, '0')}</Text>
              <Text style={[textStyles.body, styles.flagText]}>{patientFlagText(flag)}</Text>
            </View>
          ))}
        </Card>
      ) : null}
      {children}
    </PatientScreen>
  );
}

function hasTelugu(value: string) {
  return /[\u0C00-\u0C7F]/.test(value);
}

export const textStyles = StyleSheet.create({
  body: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.reading,
    lineHeight: 26,
  },
  bodyTe: {
    color: colors.ink,
    fontFamily: fonts.telugu,
    fontSize: 17,
    lineHeight: 32,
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
    paddingHorizontal: space.x4,
    paddingTop: space.x3,
    paddingBottom: space.x7,
    gap: space.x4,
  },
  masthead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.x3,
    minHeight: 44,
  },
  brand: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    flexShrink: 1,
  },
  brandMark: {
    width: 11,
    height: 11,
    borderRadius: 3,
    backgroundColor: colors.accent,
  },
  wordmark: {
    color: colors.accent,
    fontFamily: fonts.serif,
    fontSize: 22,
    lineHeight: 26,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  switchButton: {
    borderRadius: radius.pill,
    backgroundColor: colors.accentSoft,
    paddingHorizontal: 12,
    paddingVertical: 8,
    minHeight: 36,
    justifyContent: 'center',
  },
  switchPressed: {
    backgroundColor: colors.accentLine,
  },
  switchText: {
    color: colors.accent,
    fontFamily: fonts.sans,
    fontSize: 12,
    fontWeight: '600',
  },
  heading: {
    gap: space.x2,
    paddingBottom: space.x4,
    borderBottomWidth: 1,
    borderBottomColor: colors.rule,
  },
  eyebrow: {
    ...label,
    color: colors.accent,
  },
  sectionEyebrow: {
    ...label,
    color: colors.muted,
  },
  title: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.headline,
    lineHeight: 32,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    letterSpacing: -0.3,
  },
  titleTe: {
    fontFamily: fonts.telugu,
    fontSize: 28,
    lineHeight: 42,
    letterSpacing: 0,
  },
  subtitle: {
    color: colors.inkSoft,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
    lineHeight: 22,
  },
  subtitleTe: {
    fontFamily: fonts.telugu,
    fontSize: 16,
    lineHeight: 28,
  },
  switchTextTe: {
    fontFamily: fonts.telugu,
    fontSize: 13,
    lineHeight: 20,
  },
  mutedTe: {
    color: colors.muted,
    fontFamily: fonts.telugu,
    fontSize: 14,
    lineHeight: 24,
  },
  card: {
    padding: space.x4,
    gap: space.x3,
    borderWidth: 1,
    borderColor: 'rgba(15, 92, 69, 0.10)',
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    ...cardShadow,
  },
  cardWarning: {
    backgroundColor: colors.holdSoft,
    borderColor: colors.holdLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.hold,
  },
  cardNotice: {
    backgroundColor: colors.pendingSoft,
    borderColor: colors.pendingLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.pending,
  },
  cardAccent: {
    backgroundColor: colors.accentSoft,
    borderColor: colors.accentLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.accent,
  },
  sectionTitle: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 18,
    lineHeight: 24,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  sectionTitleTe: {
    fontFamily: fonts.telugu,
    fontSize: 20,
    lineHeight: 32,
    letterSpacing: 0,
  },
  scriptTe: {
    textTransform: 'none',
    letterSpacing: 0,
    fontSize: 13,
    lineHeight: 20,
    fontFamily: fonts.telugu,
  },
  alertBanner: {
    padding: space.x3,
    borderRadius: radius.sm,
    borderWidth: 1,
    borderColor: colors.holdLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.hold,
    backgroundColor: colors.holdSoft,
  },
  storageError: {
    color: colors.hold,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 20,
  },
  languageToggle: {
    flexDirection: 'row',
    alignSelf: 'flex-start',
    marginTop: space.x2,
    padding: 3,
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.accentLine,
  },
  languageOption: {
    minWidth: 88,
    minHeight: 36,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.x3,
    borderRadius: radius.pill,
  },
  languageSelected: {
    backgroundColor: colors.accent,
  },
  languageText: {
    color: colors.inkSoft,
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
    borderRadius: 4,
    alignItems: 'center',
    justifyContent: 'center',
  },
  markBar: {
    width: 10,
    height: 2.4,
    borderRadius: 2,
  },
  verifiedDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: '#10B981',
  },
  holdLabelTe: {
    textTransform: 'none',
    letterSpacing: 0,
    fontSize: 13,
  },
  holdBand: {
    gap: space.x3,
    padding: space.x4,
    borderWidth: 1,
    borderColor: colors.holdLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.hold,
    borderRadius: radius.md,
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
    flexShrink: 1,
  },
  holdHeadline: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 20,
    lineHeight: 26,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  holdHeadlineTe: {
    fontFamily: fonts.telugu,
    fontSize: 22,
    lineHeight: 34,
    letterSpacing: 0,
  },
  flagRow: {
    flexDirection: 'row',
    gap: space.x3,
    paddingTop: space.x3,
    borderTopWidth: 1,
    borderTopColor: colors.rule,
  },
  flagNumber: {
    color: colors.hold,
    fontFamily: fonts.mono,
    fontSize: sizes.micro,
    lineHeight: 24,
  },
  flagText: {
    flex: 1,
  },
  button: {
    minHeight: 48,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 22,
    paddingVertical: 12,
    borderRadius: radius.pill,
    borderWidth: 1,
  },
  buttonPrimary: {
    backgroundColor: colors.accent,
    borderColor: colors.accent,
  },
  buttonQuiet: {
    backgroundColor: colors.surface,
    borderColor: colors.accentLine,
  },
  buttonDisabled: {
    backgroundColor: colors.paper,
    borderStyle: 'dashed',
    borderColor: colors.ruleStrong,
  },
  buttonPressed: {
    opacity: 0.88,
  },
  buttonText: {
    color: colors.onAccent,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
    fontWeight: '600',
  },
  buttonTextQuiet: {
    color: colors.accent,
  },
  buttonTextDisabled: {
    color: colors.muted,
  },
});
