import { useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { router } from 'expo-router';

import {
  Card,
  CheckMark,
  colors,
  HoldMark,
  PatientScreen,
  ReviewPending,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import { demoAccounts } from '@/demoAccounts';
import { useSession } from '@/state/SessionContext';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';
import { fonts, label, sizes, space } from '@/theme';

const MONTHS = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
];

/** ISO timestamp from the review record, in the reader's local time. */
function formatWhen(iso: string) {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) {
    return iso;
  }
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${at.getDate()} ${MONTHS[at.getMonth()]} ${at.getFullYear()}, ${pad(at.getHours())}:${pad(at.getMinutes())}`;
}

export default function PlanScreen() {
  const { currentUser, currentPatientId, createdPatients, reviews, reviewPlan } = useSession();
  const [reviewer, setReviewer] = useState('');
  const [note, setNote] = useState('');
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();
  if (!bundle) {
    return (
      <PatientScreen title="Plan">
        <Card>
          {currentUser?.role === 'clinician' ? (
            <Pressable accessibilityRole="button" onPress={() => router.push('/new-patient')}>
              <Text style={textStyles.action}>+ New patient</Text>
            </Pressable>
          ) : null}
        </Card>
      </PatientScreen>
    );
  }
  const review = reviews[bundle.id];
  const localizedPlan = planTextInLanguage(bundle, selectedLanguage);
  const held = !bundle.review.verified && !review;

  if (held && currentUser?.role === 'patient') {
    return <ReviewPending bundle={bundle} />;
  }

  const isClinician = currentUser?.role === 'clinician';
  const patientName = createdPatients.find((patient) => patient.id === bundle.id)?.name
    ?? demoAccounts.find((account) => account.role === 'patient' && account.dataId === bundle.id)
      ?.name.split(' · ')[0]
    ?? 'This patient';
  const heading = isClinician
    ? patientName
    : selectedLanguage === 'te' ? 'మీ ప్రణాళిక' : 'Your plan';
  const subheading = isClinician
    ? review
      ? 'Discharge care plan, released to the patient'
      : 'Discharge care plan, under clinician review'
    : selectedLanguage === 'te'
      ? 'డిశ్చార్జ్ తర్వాత మీ సంరక్షణ ప్రణాళిక'
      : 'Your discharge care plan';

  return (
    <PatientScreen
      eyebrow={isClinician ? currentUser?.name ?? 'Clinician' : undefined}
      title={heading}
      subtitle={subheading}
    >
      {currentUser?.role === 'clinician' ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => router.push('/new-patient')}
          style={({ pressed }) => [styles.secondary, pressed && styles.pressed]}
        >
          <Text style={styles.secondaryText}>+ New patient</Text>
        </Pressable>
      ) : null}

      {review ? (
        <View style={styles.reviewRecord}>
          <CheckMark />
          <View style={styles.reviewRecordCopy}>
            <Text style={styles.reviewLabel}>Review recorded · gate open</Text>
            <Text style={styles.reviewLine}>
              Reviewed by {review.reviewer} on {formatWhen(review.timestamp)}
            </Text>
            <Text style={styles.reviewNote}>Note: {review.note}</Text>
          </View>
        </View>
      ) : null}

      {held ? (
        <View style={styles.holdBand}>
          <View style={styles.holdHead}>
            <HoldMark />
            <Text style={styles.holdLabel}>Awaiting clinician review</Text>
          </View>
          <Text style={styles.holdHeadline}>This plan is written but not cleared.</Text>
          <Text style={textStyles.body}>
            A patient account cannot see this plan, the timetable or the fridge sheet until a
            reviewer records what they checked. The plan is below so it can be read against the
            source.
          </Text>
          <View style={styles.flags}>
            {bundle.review.flags.map((flag, index) => (
              <View key={flag} style={styles.flagRow}>
                <Text style={styles.flagNumber}>{String(index + 1).padStart(2, '0')}</Text>
                <Text style={styles.flagText}>{flag}</Text>
              </View>
            ))}
          </View>
        </View>
      ) : null}

      {held && currentUser?.role === 'clinician' ? (
        <Card>
          <SectionTitle>Record the review</SectionTitle>
          <Text style={textStyles.muted}>
            The name and note are saved on this device with a timestamp. Clearing the plan is what
            lets a patient account read it.
          </Text>
          <View style={styles.field}>
            <Text style={styles.fieldLabel}>Reviewer name</Text>
            <TextInput
              accessibilityLabel="Reviewer name"
              onChangeText={setReviewer}
              placeholder="Full name"
              placeholderTextColor={colors.muted}
              style={styles.input}
              value={reviewer}
            />
          </View>
          <View style={styles.field}>
            <Text style={styles.fieldLabel}>Review note</Text>
            <TextInput
              accessibilityLabel="Review note"
              multiline
              onChangeText={setNote}
              placeholder="What did you check or correct?"
              placeholderTextColor={colors.muted}
              style={[styles.input, styles.noteInput]}
              value={note}
            />
          </View>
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
              styles.primary,
              (!reviewer.trim() || !note.trim()) && styles.primaryDisabled,
              pressed && styles.pressed,
            ]}
          >
            <Text style={styles.primaryText}>Record review for this demo session</Text>
          </Pressable>
        </Card>
      ) : null}

      {held && currentUser?.role === 'clinician' ? (
        <Card>
          <Text style={styles.sourceLabel}>Source summary</Text>
          <Text style={styles.source}>{bundle.sourceText}</Text>
        </Card>
      ) : null}

      {selectedLanguage === 'te' || createdPatients.some((p) => p.id === currentPatientId) ? (
        <Card>
          {localizedPlan ? (
            <Text style={selectedLanguage === 'te' ? styles.planTe : textStyles.body}>
              {localizedPlan}
            </Text>
          ) : (
            <Text style={textStyles.body}>
              ఈ బండిల్‌లో తెలుగు ప్రణాళిక లేదు. Englishలో చూపించడానికి English ఎంచుకోండి.
            </Text>
          )}
        </Card>
      ) : (
        <>
          <Card>
            <Text style={styles.sourceLabel}>Diagnosis</Text>
            <Text style={textStyles.body}>{bundle.diagnosisSummary.text}</Text>
          </Card>

          <Card>
            <SectionTitle>Your medicines</SectionTitle>
            {bundle.medications.map((medicine, index) => (
              <View
                key={`${medicine.name}-${medicine.source_quote}`}
                style={[styles.item, index > 0 && styles.itemDivided]}
              >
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
            <View style={styles.warningCard}>
              <Text style={styles.warningLabel}>When to get help</Text>
              {bundle.warnings.map((warning) => (
                <Text key={warning.source_quote} style={textStyles.body}>
                  {warning.text}
                </Text>
              ))}
            </View>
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
    gap: space.x1,
    paddingTop: space.x3,
  },
  itemDivided: {
    borderTopWidth: 1,
    borderTopColor: colors.rule,
  },
  sourceLabel: {
    ...label,
  },
  source: {
    color: colors.inkSoft,
    fontFamily: fonts.mono,
    fontSize: 12,
    lineHeight: 19,
  },
  planTe: {
    color: colors.ink,
    fontSize: sizes.reading,
    lineHeight: 30,
  },
  field: {
    gap: space.x1,
  },
  fieldLabel: {
    ...label,
    color: colors.inkSoft,
  },
  input: {
    minHeight: 46,
    paddingHorizontal: space.x3,
    paddingVertical: space.x2,
    borderWidth: 1,
    borderColor: colors.ruleStrong,
    borderRadius: 2,
    color: colors.ink,
    backgroundColor: colors.paper,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
  },
  noteInput: {
    minHeight: 92,
    textAlignVertical: 'top',
  },
  primary: {
    alignItems: 'center',
    paddingVertical: 14,
    paddingHorizontal: space.x4,
    borderRadius: 2,
    backgroundColor: colors.accent,
  },
  primaryDisabled: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.ruleStrong,
    borderStyle: 'dashed',
  },
  primaryText: {
    color: colors.onAccent,
    fontFamily: fonts.sans,
    fontSize: sizes.body,
    fontWeight: '600',
  },
  pressed: {
    opacity: 0.85,
  },
  secondary: {
    alignSelf: 'flex-start',
    paddingHorizontal: space.x3,
    paddingVertical: space.x2,
    borderWidth: 1,
    borderColor: colors.accentLine,
    borderRadius: 2,
    backgroundColor: colors.surface,
  },
  secondaryText: {
    color: colors.accent,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    fontWeight: '600',
  },
  reviewRecord: {
    flexDirection: 'row',
    gap: space.x3,
    alignItems: 'flex-start',
    padding: space.x3,
    borderWidth: 1,
    borderColor: colors.accentLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.accent,
    borderRadius: 2,
    backgroundColor: colors.accentSoft,
  },
  reviewRecordCopy: {
    gap: 2,
    flexShrink: 1,
  },
  reviewLabel: {
    ...label,
    color: colors.accent,
  },
  reviewLine: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.body,
    lineHeight: 21,
  },
  reviewNote: {
    color: colors.inkSoft,
    fontFamily: fonts.sans,
    fontSize: 12,
    lineHeight: 18,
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
  flags: {
    gap: space.x2,
  },
  flagRow: {
    flexDirection: 'row',
    gap: space.x3,
    paddingTop: space.x2,
    borderTopWidth: 1,
    borderTopColor: colors.holdLine,
  },
  flagNumber: {
    color: colors.hold,
    fontFamily: fonts.mono,
    fontSize: sizes.micro,
    lineHeight: 24,
  },
  flagText: {
    color: colors.ink,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 21,
    flexShrink: 1,
  },
  warningCard: {
    gap: space.x2,
    padding: space.x4,
    borderWidth: 1,
    borderColor: colors.holdLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.hold,
    borderRadius: 2,
    backgroundColor: colors.surface,
  },
  warningLabel: {
    ...label,
    color: colors.hold,
  },
});
