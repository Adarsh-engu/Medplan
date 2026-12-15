import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { router } from 'expo-router';

import {
  Card,
  colors,
  PatientScreen,
  ReviewPending,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import { useSession } from '@/state/SessionContext';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';

export default function PlanScreen() {
  const { currentUser, reviews, reviewPlan } = useSession();
  const [reviewer, setReviewer] = useState('');
  const [note, setNote] = useState('');
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();
  if (!bundle) {
    return (
      <PatientScreen title="Plan">
        <Card>
          <Text style={textStyles.body}>No patient plan is selected.</Text>
        </Card>
      </PatientScreen>
    );
  }
  const review = reviews[bundle.id];
  const localizedPlan = planTextInLanguage(bundle, selectedLanguage);

  if (!bundle.review.verified && !review && currentUser?.role === 'patient') {
    return <ReviewPending bundle={bundle} />;
  }

  return (
    <PatientScreen
      title={selectedLanguage === 'te' ? 'మీ ప్రణాళిక' : 'Your plan'}
      subtitle={
        selectedLanguage === 'te'
          ? 'డిశ్చార్జ్ తర్వాత మీ సంరక్షణ ప్రణాళిక'
          : 'Your discharge care plan'
      }
    >
      {currentUser?.role === 'clinician' ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => router.push('/new-patient')}
          style={({ pressed }) => [styles.newPatientButton, pressed && styles.pressed]}
        >
          <Text style={styles.newPatientText}>+ New patient</Text>
        </Pressable>
      ) : null}
      {!bundle.review.verified ? (
        <Card>
          <SectionTitle>Review required</SectionTitle>
          <Text style={textStyles.body}>
            This generated plan is visible to clinician demo accounts for review only. It will
            remain hidden from patient accounts until a reviewer records a note.
          </Text>
          {bundle.review.flags.map((flag) => (
            <Text key={flag} style={textStyles.muted}>
              • {flag}
            </Text>
          ))}
          <Text style={styles.label}>Source summary</Text>
          <Text style={textStyles.muted}>{bundle.sourceText}</Text>
          {review ? (
            <Text style={textStyles.muted}>
              Reviewed by {review.reviewer} at {review.timestamp}. Note: {review.note}
            </Text>
          ) : currentUser?.role === 'clinician' ? (
            <View style={styles.reviewForm}>
              <TextInput
                accessibilityLabel="Reviewer name"
                onChangeText={setReviewer}
                placeholder="Reviewer name"
                style={styles.input}
                value={reviewer}
              />
              <TextInput
                accessibilityLabel="Review note"
                multiline
                onChangeText={setNote}
                placeholder="Review note"
                style={[styles.input, styles.noteInput]}
                value={note}
              />
              <Pressable
                accessibilityRole="button"
                disabled={!reviewer.trim() || !note.trim()}
                onPress={() =>
                  reviewPlan(bundle.id, {
                    reviewer: reviewer.trim(),
                    timestamp: new Date().toISOString(),
                    note: note.trim(),
                  })
                }
                style={({ pressed }) => [
                  styles.reviewButton,
                  (!reviewer.trim() || !note.trim()) && styles.disabledButton,
                  pressed && styles.pressed,
                ]}
              >
                <Text style={styles.reviewButtonText}>Record review for this demo session</Text>
              </Pressable>
            </View>
          ) : null}
        </Card>
      ) : null}

      {selectedLanguage === 'te' ? (
        <Card>
          {localizedPlan ? (
            <Text style={textStyles.body}>{localizedPlan}</Text>
          ) : (
            <Text style={textStyles.body}>
              ఈ బండిల్‌లో తెలుగు ప్రణాళిక లేదు. Englishలో చూపించడానికి English ఎంచుకోండి.
            </Text>
          )}
        </Card>
      ) : (
        <>
      <Card>
        <Text style={styles.label}>Diagnosis</Text>
        <Text style={textStyles.body}>{bundle.diagnosisSummary.text}</Text>
      </Card>

      <Card>
        <SectionTitle>Your medicines</SectionTitle>
        {bundle.medications.map((medicine) => (
          <View key={`${medicine.name}-${medicine.source_quote}`} style={styles.item}>
            <Text style={textStyles.medicineName}>{medicine.name}</Text>
            <Text style={textStyles.body}>
              {[medicine.dose, medicine.route, medicine.frequency].filter(Boolean).join(' · ')}
            </Text>
            {medicine.duration_text || medicine.duration_days ? (
              <Text style={textStyles.muted}>
                {medicine.duration_text ?? `For ${medicine.duration_days} days`}
              </Text>
            ) : null}
            {medicine.with_food === true ? (
              <Text style={textStyles.muted}>Take with food</Text>
            ) : null}
          </View>
        ))}
      </Card>

      {bundle.stopMedicines.length > 0 ? (
        <Card>
          <SectionTitle>Medicines to stop</SectionTitle>
          {bundle.stopMedicines.map((item) => (
            <Text key={item.source_quote} style={textStyles.body}>
              {item.text}
            </Text>
          ))}
        </Card>
      ) : null}

      {bundle.continuePreviousMedications ? (
        <Card>
          <SectionTitle>Previous medicines</SectionTitle>
          <Text style={textStyles.body}>
            Continue the medicines you were already taking as before.
          </Text>
        </Card>
      ) : null}

      {bundle.warnings.length > 0 ? (
        <Card>
          <SectionTitle>When to get help</SectionTitle>
          {bundle.warnings.map((warning) => (
            <Text key={warning.source_quote} style={textStyles.body}>
              {warning.text}
            </Text>
          ))}
        </Card>
      ) : null}

      {bundle.followUps.length > 0 ? (
        <Card>
          <SectionTitle>Follow-up</SectionTitle>
          {bundle.followUps.map((followUp) => (
            <Text key={followUp.source_quote} style={textStyles.body}>
              {[followUp.when, followUp.instruction].filter(Boolean).join(' · ')}
            </Text>
          ))}
        </Card>
      ) : null}

      {bundle.woundCare.length > 0 ? (
        <Card>
          <SectionTitle>Wound care</SectionTitle>
          {bundle.woundCare.map((item) => (
            <Text key={item.source_quote} style={textStyles.body}>
              {item.text}
            </Text>
          ))}
        </Card>
      ) : null}

      {bundle.instructions.length > 0 || bundle.lifestyleAdvice.length > 0 || bundle.diet.length > 0 ? (
        <Card>
          <SectionTitle>Daily instructions</SectionTitle>
          {[...bundle.instructions, ...bundle.diet, ...bundle.lifestyleAdvice].map((item) => (
            <Text key={item.source_quote} style={textStyles.body}>
              {item.text}
            </Text>
          ))}
        </Card>
      ) : null}
        </>
      )}
    </PatientScreen>
  );
}

const styles = StyleSheet.create({
  item: {
    gap: 5,
    paddingTop: 10,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  label: {
    color: colors.accent,
    fontSize: 13,
    fontWeight: '700',
    textTransform: 'uppercase',
  },
  reviewForm: {
    gap: 10,
  },
  input: {
    minHeight: 48,
    paddingHorizontal: 12,
    paddingVertical: 10,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    color: colors.ink,
    backgroundColor: '#FFFFFF',
    fontSize: 15,
  },
  noteInput: {
    minHeight: 90,
    textAlignVertical: 'top',
  },
  reviewButton: {
    alignItems: 'center',
    padding: 13,
    borderRadius: 10,
    backgroundColor: colors.accent,
  },
  disabledButton: {
    opacity: 0.45,
  },
  pressed: {
    opacity: 0.75,
  },
  reviewButtonText: {
    color: '#FFFFFF',
    fontWeight: '700',
  },
  newPatientButton: {
    alignSelf: 'flex-start',
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderWidth: 1,
    borderColor: colors.accent,
    borderRadius: 10,
    backgroundColor: '#FFFFFF',
  },
  newPatientText: {
    color: colors.accent,
    fontSize: 14,
    fontWeight: '700',
  },
});
