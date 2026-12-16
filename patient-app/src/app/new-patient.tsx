import { Redirect, router } from 'expo-router';
import { useState } from 'react';
import {
  Platform,
  Pressable,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { colors } from '@/components/PatientScreen';
import { fonts, label, sizes, space } from '@/theme';
import { useSession } from '@/state/SessionContext';
import type { PatientLanguage } from '@/demoAccounts';

export default function NewPatientScreen() {
  const { currentUser, createPatient, requestPatientPlan } = useSession();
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
      const patient = await createPatient({
        name,
        age: parsedAge,
        language,
        diagnosis,
        dischargeSummary,
      });
      router.replace('/(tabs)/plan');
      void requestPatientPlan(patient.id, patient);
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
          Synthetic demo only. This sends the summary to your configured demo server for generation. Do not enter real patient data.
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
  safeArea: { flex: 1, backgroundColor: colors.paper },
  content: { padding: space.x5, paddingBottom: space.x7, gap: space.x4 },
  eyebrow: { ...label, color: colors.accent },
  title: {
    color: colors.ink, fontFamily: fonts.serif, fontSize: 26, lineHeight: 32,
    fontWeight: Platform.OS === 'android' ? '700' : '600', letterSpacing: -0.4,
  },
  subtitle: {
    color: colors.muted, fontFamily: fonts.sans, fontSize: sizes.small, lineHeight: 20,
    paddingBottom: space.x2, borderBottomWidth: 1, borderBottomColor: colors.rule,
  },
  field: { gap: space.x1 },
  label: { ...label, color: colors.inkSoft },
  input: {
    minHeight: 46, paddingHorizontal: space.x3, paddingVertical: space.x2,
    borderWidth: 1, borderColor: colors.ruleStrong, borderRadius: 2, color: colors.ink,
    backgroundColor: colors.surface, fontFamily: fonts.sans, fontSize: sizes.body,
  },
  summaryInput: {
    minHeight: 168, fontFamily: fonts.mono, fontSize: 12, lineHeight: 19,
    textAlignVertical: 'top',
  },
  languageRow: { flexDirection: 'row', gap: space.x2 },
  languageOption: {
    minWidth: 108, alignItems: 'center', paddingVertical: space.x3, borderWidth: 1,
    borderColor: colors.ruleStrong, borderRadius: 2, backgroundColor: colors.surface,
  },
  languageSelected: { borderColor: colors.accent, backgroundColor: colors.accentSoft },
  languageText: { color: colors.muted, fontFamily: fonts.sans, fontSize: sizes.body },
  languageTextSelected: { color: colors.accent, fontWeight: '600' },
  error: { color: colors.hold, fontFamily: fonts.sans, fontSize: sizes.small, lineHeight: 19 },
  submit: { alignItems: 'center', paddingVertical: 14, borderRadius: 2, backgroundColor: colors.accent },
  submitText: {
    color: colors.onAccent, fontFamily: fonts.sans, fontSize: sizes.body, fontWeight: '600',
  },
  disabled: { opacity: 0.5 },
  pressed: { opacity: 0.85 },
  cancel: { alignItems: 'center', paddingVertical: space.x2 },
  cancelText: {
    color: colors.muted, fontFamily: fonts.sans, fontSize: sizes.small, fontWeight: '600',
  },
});
