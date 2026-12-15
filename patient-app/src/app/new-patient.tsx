import { Redirect, router } from 'expo-router';
import { useState } from 'react';
import {
  Pressable,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { colors } from '@/components/PatientScreen';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage } from '@/demoAccounts';

export default function NewPatientScreen() {
  const { currentUser, createPatient } = useSession();
  const [name, setName] = useState('');
  const [age, setAge] = useState('');
  const [language, setLanguage] = useState<PatientLanguage>('en');
  const [diagnosis, setDiagnosis] = useState('');
  const [dischargeSummary, setDischargeSummary] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  if (currentUser?.role !== 'clinician') {
    return <Redirect href="/(tabs)/plan" />;
  }

  const submit = async () => {
    const parsedAge = Number(age);
    if (
      !name.trim() ||
      !Number.isInteger(parsedAge) ||
      parsedAge <= 0 ||
      parsedAge > 130 ||
      !diagnosis.trim() ||
      !dischargeSummary.trim()
    ) {
      setError('Enter a name, age from 1 to 130, diagnosis, and discharge summary.');
      return;
    }

    setSaving(true);
    setError('');
    try {
      await createPatient({
        name,
        age: parsedAge,
        language,
        diagnosis,
        dischargeSummary,
      });
      router.replace('/(tabs)/plan');
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : String(submitError));
      setSaving(false);
    }
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={styles.eyebrow}>CLINICIAN</Text>
        <Text style={styles.title}>New patient</Text>
        <Text style={styles.subtitle}>
          Details stay on this device. The care plan will use a labelled sample bundle until
          generation is connected.
        </Text>

        <View style={styles.field}>
          <Text style={styles.label}>Name</Text>
          <TextInput
            accessibilityLabel="Patient name"
            autoCapitalize="words"
            onChangeText={setName}
            placeholder="Patient name"
            style={styles.input}
            value={name}
          />
        </View>

        <View style={styles.field}>
          <Text style={styles.label}>Age</Text>
          <TextInput
            accessibilityLabel="Patient age"
            onChangeText={setAge}
            placeholder="Age in years"
            style={styles.input}
            value={age}
          />
        </View>

        <View style={styles.field}>
          <Text style={styles.label}>Language</Text>
          <View style={styles.languageRow}>
            {(['en', 'te'] as const).map((option) => (
              <Pressable
                key={option}
                accessibilityRole="button"
                onPress={() => setLanguage(option)}
                style={[styles.languageOption, language === option && styles.languageSelected]}
              >
                <Text style={[styles.languageText, language === option && styles.languageTextSelected]}>
                  {option === 'en' ? 'English' : 'తెలుగు'}
                </Text>
              </Pressable>
            ))}
          </View>
        </View>

        <View style={styles.field}>
          <Text style={styles.label}>Diagnosis</Text>
          <TextInput
            accessibilityLabel="Diagnosis"
            onChangeText={setDiagnosis}
            placeholder="Diagnosis"
            style={styles.input}
            value={diagnosis}
          />
        </View>

        <View style={styles.field}>
          <Text style={styles.label}>Discharge summary</Text>
          <TextInput
            accessibilityLabel="Discharge summary"
            multiline
            onChangeText={setDischargeSummary}
            placeholder="Paste discharge summary"
            style={[styles.input, styles.summaryInput]}
            textAlignVertical="top"
            value={dischargeSummary}
          />
        </View>

        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Pressable
          accessibilityRole="button"
          disabled={saving}
          onPress={() => void submit()}
          style={({ pressed }) => [
            styles.submit,
            saving && styles.disabled,
            pressed && styles.pressed,
          ]}
        >
          <Text style={styles.submitText}>{saving ? 'Saving…' : 'Save and open plan'}</Text>
        </Pressable>
        <Pressable accessibilityRole="button" onPress={() => router.back()} style={styles.cancel}>
          <Text style={styles.cancelText}>Cancel</Text>
        </Pressable>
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
    padding: 22,
    paddingBottom: 36,
    gap: 18,
  },
  eyebrow: {
    color: colors.accent,
    fontSize: 13,
    fontWeight: '700',
    letterSpacing: 1,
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
  field: {
    gap: 7,
  },
  label: {
    color: colors.ink,
    fontSize: 14,
    fontWeight: '600',
  },
  input: {
    minHeight: 48,
    paddingHorizontal: 12,
    paddingVertical: 10,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    color: colors.ink,
    backgroundColor: colors.surface,
    fontSize: 15,
  },
  summaryInput: {
    minHeight: 160,
  },
  languageRow: {
    flexDirection: 'row',
    gap: 10,
  },
  languageOption: {
    minWidth: 110,
    alignItems: 'center',
    padding: 12,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    backgroundColor: colors.surface,
  },
  languageSelected: {
    borderColor: colors.accent,
    backgroundColor: '#E8F2ED',
  },
  languageText: {
    color: colors.muted,
    fontSize: 15,
  },
  languageTextSelected: {
    color: colors.accent,
    fontWeight: '700',
  },
  error: {
    color: '#A33131',
    fontSize: 14,
    lineHeight: 20,
  },
  submit: {
    alignItems: 'center',
    padding: 15,
    borderRadius: 11,
    backgroundColor: colors.accent,
  },
  submitText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
  disabled: {
    opacity: 0.55,
  },
  pressed: {
    opacity: 0.75,
  },
  cancel: {
    alignItems: 'center',
    padding: 10,
  },
  cancelText: {
    color: colors.accent,
    fontWeight: '600',
  },
});
