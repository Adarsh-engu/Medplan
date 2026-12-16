import { StyleSheet, Text, View } from 'react-native';

import {
  Card,
  colors,
  PatientScreen,
  PlanHeld,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import { useSession } from '@/state/SessionContext';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';
import { label, sizes, space } from '@/theme';

export default function PlanScreen() {
  const { accounts, currentPatientId } = useSession();
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();
  const account = accounts.find((patient) => patient.dataId === currentPatientId);

  if (!bundle) {
    return (
      <PatientScreen title="Plan">
        <Card>
          <Text style={textStyles.body}>No verified plan is available for this account.</Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified) {
    return <PlanHeld bundle={bundle} />;
  }

  const heading = selectedLanguage === 'te' ? 'మీ ప్రణాళిక' : 'Your plan';
  const subheading = selectedLanguage === 'te'
    ? 'డిశ్చార్జ్ తర్వాత మీ సంరక్షణ ప్రణాళిక'
    : 'Your discharge care plan';
  const localizedPlan = planTextInLanguage(bundle, selectedLanguage);
  const showGeneratedPlan = account?.generation?.status === 'ready';

  return (
    <PatientScreen title={heading} subtitle={subheading}>
      {selectedLanguage === 'te' || showGeneratedPlan ? (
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
  planTe: {
    color: colors.ink,
    fontSize: sizes.reading,
    lineHeight: 30,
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
