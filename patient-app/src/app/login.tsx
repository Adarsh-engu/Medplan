import { Redirect, router } from 'expo-router';
import { useEffect } from 'react';
import {
  Platform,
  Pressable,
  RefreshControl,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { colors } from '@/components/PatientScreen';
import { fonts, label, sizes, space } from '@/theme';
import { useSession } from '@/state/SessionContext';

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
    localDataLoaded,
    storageError,
  } = useSession();
  useEffect(() => {
    void refreshAccounts();
  }, [refreshAccounts]);
  if (currentUser) {
    return <Redirect href="/(tabs)/plan" />;
  }

  return (
    <SafeAreaView style={styles.safeArea}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl refreshing={accountsLoading} onRefresh={() => void refreshAccounts()} />
        }
      >
        <View style={styles.masthead}>
          <View style={styles.mark} />
          <Text style={styles.wordmark}>medplain</Text>
          <Text style={styles.mastheadTag}>Hospital care</Text>
        </View>

        <View style={styles.intro}>
          <Text style={styles.title}>Your care plan, in one place.</Text>
          <Text style={styles.subtitle}>
            Your discharge plan, the medicine times, and a sheet for the fridge. Choose an account
            to continue.
          </Text>
        </View>

        <View style={styles.register}>
          {accounts.map((account, index) => (
            <Pressable
              key={account.id}
              accessibilityRole="button"
              disabled={!localDataLoaded || !accountsLoaded || accountsLoading}
              onPress={() => {
                signIn(account);
                router.replace('/(tabs)/plan');
              }}
              style={({ pressed }) => [
                styles.account,
                index > 0 && styles.accountDivided,
                (!localDataLoaded || !accountsLoaded || accountsLoading) && styles.disabled,
                pressed && styles.pressed,
              ]}
            >
              <View style={styles.accountCopy}>
                <Text style={styles.accountName}>{account.name}</Text>
                <Text style={styles.accountRole}>
                  {(patientLanguages[account.dataId] ?? account.language) === 'te'
                    ? 'తెలుగు'
                    : 'English'}
                  {account.age ? ` · age ${account.age}` : ''}
                </Text>
              </View>
              <Text style={styles.role}>PATIENT</Text>
            </Pressable>
          ))}
          {accountsLoaded && accounts.length === 0 ? (
            <Text style={styles.emptyAccounts}>
              No patient accounts yet. Assign a generated plan from the web dashboard.
            </Text>
          ) : null}
        </View>

        <Text style={styles.note}>
          {!accountsLoaded || accountsLoading
            ? 'Loading patient accounts from the MedPlan server…'
            : 'Patient accounts are provided by the MedPlan server.'}
        </Text>
        {accountsError ? <Text style={styles.error}>{accountsError}</Text> : null}
        {storageError ? <Text style={styles.error}>{storageError}</Text> : null}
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
    justifyContent: 'center',
    paddingHorizontal: space.x5,
    paddingVertical: space.x7,
    gap: space.x6,
  },
  masthead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.x2,
    paddingBottom: space.x3,
    borderBottomWidth: 1,
    borderBottomColor: colors.rule,
  },
  mark: {
    width: 9,
    height: 9,
    backgroundColor: colors.accent,
  },
  wordmark: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 20,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    letterSpacing: -0.2,
  },
  mastheadTag: {
    ...label,
    marginLeft: 'auto',
  },
  intro: {
    gap: space.x3,
  },
  title: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.display,
    lineHeight: 36,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    letterSpacing: -0.5,
  },
  subtitle: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
    lineHeight: 23,
  },
  register: {
    borderWidth: 1,
    borderColor: colors.rule,
    borderRadius: 2,
    backgroundColor: colors.surface,
  },
  emptyAccounts: {
    padding: space.x4,
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 20,
  },
  account: {
    minHeight: 68,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.x4,
    paddingVertical: space.x3,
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
    fontSize: 17,
    lineHeight: 22,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
  },
  accountRole: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
  },
  role: {
    ...label,
    color: colors.accent,
  },
  note: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: 12,
    lineHeight: 18,
    textAlign: 'center',
  },
  error: {
    color: colors.hold,
    fontFamily: fonts.sans,
    fontSize: 12,
    lineHeight: 18,
    textAlign: 'center',
  },
});
