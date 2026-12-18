import { Redirect, router } from 'expo-router';
import { useEffect } from 'react';
import {
  ActivityIndicator,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AlertBanner, colors, LanguageToggle } from '@/components/PatientScreen';
import type { PatientLanguage } from '@/demoAccounts';
import { useSession } from '@/state/SessionContext';
import { cardShadow, fonts, label, radius, sizes, space } from '@/theme';

export default function LoginScreen() {
  const {
    currentUser,
    accounts,
    accountsLoading,
    accountsLoaded,
    accountsError,
    refreshAccounts,
    signIn,
    patientLanguages,
    setPatientLanguage,
    localDataLoaded,
    storageError,
  } = useSession();
  useEffect(() => {
    void refreshAccounts();
  }, [refreshAccounts]);
  if (currentUser) {
    return <Redirect href="/(tabs)/plan" />;
  }

  const waiting = !localDataLoaded || !accountsLoaded || accountsLoading;

  return (
    <SafeAreaView style={styles.safeArea}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl
            refreshing={accountsLoading}
            onRefresh={() => void refreshAccounts()}
            tintColor={colors.accent}
            colors={[colors.accent]}
          />
        }
      >
        <View style={styles.hero}>
          <View style={styles.brandRow}>
            <View style={styles.brand}>
              <View style={styles.mark} />
              <Text style={styles.wordmark}>medplain</Text>
            </View>
            <Text style={styles.pill}>Hospital care</Text>
          </View>
          <Text style={styles.title}>Your care plan, in one place.</Text>
          <Text style={styles.subtitle}>
            Your discharge plan, the medicine times, and a sheet for the fridge. Choose your
            account, then choose English or Telugu.
          </Text>
          <Text style={styles.subtitleTe}>
            మీ డిశ్చార్జ్ ప్రణాళిక, మందుల సమయాలు, ఫ్రిజ్ షీట్ ఇక్కడ ఉంటాయి. ఖాతాను ఎంచుకోండి.
          </Text>
        </View>

        <View style={styles.register}>
          {accountsLoading && accounts.length === 0 ? (
            <View style={styles.loadingRow}>
              <ActivityIndicator color={colors.accent} />
              <Text style={styles.loadingText}>Loading patient accounts…</Text>
            </View>
          ) : null}
          {accounts.map((account, index) => {
            const selectedLanguage: PatientLanguage =
              patientLanguages[account.dataId] ?? account.language;
            return (
              <View key={account.id} style={index > 0 ? styles.accountDivided : undefined}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel={`Continue as ${account.name}`}
                  disabled={waiting}
                  onPress={() => {
                    signIn(account);
                    router.replace('/(tabs)/plan');
                  }}
                  style={({ pressed }) => [
                    styles.account,
                    waiting && styles.disabled,
                    pressed && styles.pressed,
                  ]}
                >
                  <View style={styles.accountCopy}>
                    <Text style={styles.accountName}>{account.name}</Text>
                    <Text style={styles.accountRole}>
                      {account.age ? `Age ${account.age}` : 'Patient'}
                      {selectedLanguage === 'te' ? ' · తెలుగు' : ' · English'}
                    </Text>
                    {account.diagnosis ? (
                      <Text style={styles.diagnosis}>{account.diagnosis}</Text>
                    ) : null}
                  </View>
                  <Text style={styles.continue}>Continue</Text>
                </Pressable>
                <View style={styles.languageRow}>
                  <Text style={styles.languageLabel}>Language</Text>
                  <LanguageToggle
                    selected={selectedLanguage}
                    onSelect={(language) => setPatientLanguage(account.dataId, language)}
                  />
                </View>
              </View>
            );
          })}
          {accountsLoaded && accounts.length === 0 ? (
            <View style={styles.empty}>
              <Text style={styles.emptyTitle}>No patient accounts yet</Text>
              <Text style={styles.emptyBody}>
                Assign a generated plan from the web dashboard, then pull down to refresh.
              </Text>
            </View>
          ) : null}
        </View>

        <Text style={styles.note}>
          {!accountsLoaded || accountsLoading
            ? 'Loading patient accounts from the MedPlan server…'
            : 'Patient accounts are provided by the MedPlan server.'}
        </Text>
        {accountsError ? <AlertBanner>{accountsError}</AlertBanner> : null}
        {storageError ? <AlertBanner>{storageError}</AlertBanner> : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.paper,
  },
  content: {
    flexGrow: 1,
    paddingHorizontal: space.x4,
    paddingVertical: space.x6,
    gap: space.x5,
  },
  hero: {
    gap: space.x3,
    padding: space.x5,
    borderRadius: radius.lg,
    backgroundColor: colors.accentSoft,
    borderWidth: 1,
    borderColor: colors.accentLine,
  },
  brandRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.x3,
  },
  brand: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  mark: {
    width: 11,
    height: 11,
    borderRadius: 3,
    backgroundColor: colors.accent,
  },
  wordmark: {
    color: colors.accent,
    fontFamily: fonts.serif,
    fontSize: 22,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  pill: {
    ...label,
    color: colors.accent,
    backgroundColor: colors.surface,
    borderRadius: radius.pill,
    overflow: 'hidden',
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  title: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.display,
    lineHeight: 36,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    letterSpacing: -0.4,
  },
  subtitle: {
    color: colors.inkSoft,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
    lineHeight: 23,
  },
  subtitleTe: {
    color: colors.inkSoft,
    fontFamily: fonts.telugu,
    fontSize: 15,
    lineHeight: 26,
  },
  register: {
    borderWidth: 1,
    borderColor: 'rgba(15, 92, 69, 0.10)',
    borderRadius: radius.lg,
    backgroundColor: colors.surface,
    overflow: 'hidden',
    ...cardShadow,
  },
  loadingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.x3,
    padding: space.x4,
  },
  loadingText: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
  },
  account: {
    minHeight: 72,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.x3,
    paddingHorizontal: space.x4,
    paddingTop: space.x4,
    paddingBottom: space.x2,
  },
  accountDivided: {
    borderTopWidth: 1,
    borderTopColor: colors.rule,
  },
  pressed: {
    backgroundColor: colors.accentSoft,
  },
  disabled: {
    opacity: 0.55,
  },
  accountCopy: {
    gap: 3,
    flexShrink: 1,
  },
  accountName: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 18,
    lineHeight: 24,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  accountRole: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 18,
  },
  diagnosis: {
    color: colors.inkSoft,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 20,
    marginTop: 2,
  },
  continue: {
    color: colors.accent,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    fontWeight: '600',
  },
  languageRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.x3,
    paddingHorizontal: space.x4,
    paddingBottom: space.x4,
  },
  languageLabel: {
    ...label,
  },
  empty: {
    gap: space.x2,
    padding: space.x5,
  },
  emptyTitle: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 18,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  emptyBody: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 20,
  },
  note: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: 12,
    lineHeight: 18,
    textAlign: 'center',
  },
});
