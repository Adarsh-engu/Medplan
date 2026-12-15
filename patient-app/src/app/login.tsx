import { Redirect, router } from 'expo-router';
import { Pressable, SafeAreaView, ScrollView, StyleSheet, Text, View } from 'react-native';

import { demoAccounts } from '@/demoAccounts';
import type { DemoAccount } from '@/demoAccounts';
import { colors } from '@/components/PatientScreen';
import { useSession } from '@/state/SessionContext';

export default function LoginScreen() {
  const {
    currentUser,
    signIn,
    createdPatients,
    patientLanguages,
    clearSavedReviews,
    localDataLoaded,
    reviewStorageError,
  } = useSession();
  if (currentUser) {
    return <Redirect href="/(tabs)/plan" />;
  }
  const accounts: DemoAccount[] = [
    ...demoAccounts,
    ...createdPatients.map((patient) => ({
      id: patient.id,
      name: patient.name,
      role: 'patient' as const,
      dataId: patient.id,
      language: patient.language,
      age: patient.age,
      isCreated: true,
    })),
  ];

  return (
    <SafeAreaView style={styles.safeArea}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.intro}>
          <Text style={styles.eyebrow}>HOSPITAL CARE</Text>
          <Text style={styles.title}>Your care plan, in one place.</Text>
          <Text style={styles.subtitle}>Choose a demo account to continue.</Text>
        </View>
        <View style={styles.accountList}>
          {accounts.map((account) => (
            <Pressable
              key={account.id}
              accessibilityRole="button"
              disabled={!localDataLoaded}
              onPress={() => {
                signIn(account);
                router.replace('/(tabs)/plan');
              }}
              style={({ pressed }) => [
                styles.account,
                !localDataLoaded && styles.disabled,
                pressed && styles.pressed,
              ]}
            >
              <View style={styles.accountCopy}>
                <Text style={styles.accountName}>{account.name}</Text>
                <Text style={styles.accountRole}>
                  {account.role === 'patient' ? 'Patient' : 'Clinician'} ·{' '}
                  {(patientLanguages[account.dataId] ?? account.language) === 'te'
                    ? 'Telugu'
                    : 'English'}
                  {account.age ? ` · age ${account.age}` : ''}
                </Text>
              </View>
              <Text style={styles.arrow}>›</Text>
            </Pressable>
          ))}
        </View>
        <Text style={styles.note}>
          {localDataLoaded
            ? 'Demo sign-in is local. No password or server account is used.'
            : 'Loading local patients and reviews…'}
        </Text>
        {reviewStorageError ? <Text style={styles.error}>{reviewStorageError}</Text> : null}
        {localDataLoaded ? (
          <Pressable
            accessibilityRole="button"
            onPress={clearSavedReviews}
            style={styles.clearButton}
          >
            <Text style={styles.clearText}>Clear saved reviews for testing</Text>
          </Pressable>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.background,
  },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    padding: 24,
    gap: 28,
  },
  intro: {
    gap: 10,
  },
  eyebrow: {
    color: colors.accent,
    fontSize: 13,
    fontWeight: '700',
    letterSpacing: 1,
  },
  title: {
    color: colors.ink,
    fontSize: 32,
    fontWeight: '700',
    lineHeight: 39,
  },
  subtitle: {
    color: colors.muted,
    fontSize: 16,
  },
  accountList: {
    gap: 12,
  },
  account: {
    minHeight: 76,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    paddingVertical: 14,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  pressed: {
    opacity: 0.72,
  },
  disabled: {
    opacity: 0.55,
  },
  accountCopy: {
    gap: 4,
  },
  accountName: {
    color: colors.ink,
    fontSize: 16,
    fontWeight: '600',
  },
  accountRole: {
    color: colors.muted,
    fontSize: 14,
  },
  arrow: {
    color: colors.accent,
    fontSize: 28,
  },
  note: {
    color: colors.muted,
    fontSize: 13,
    lineHeight: 19,
    textAlign: 'center',
  },
  error: {
    color: '#A33131',
    fontSize: 13,
    lineHeight: 19,
    textAlign: 'center',
  },
  clearButton: {
    alignSelf: 'center',
    padding: 8,
  },
  clearText: {
    color: colors.accent,
    fontSize: 13,
    textDecorationLine: 'underline',
  },
});
