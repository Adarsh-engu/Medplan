import { StyleSheet, Text, View } from 'react-native';

import {
  Card,
  colors,
  PatientScreen,
  PlanHeld,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';
import { label, sizes, space } from '@/theme';

export default function PlanScreen() {
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();

  if (!bundle) {
    return (
      <PatientScreen title={selectedLanguage === 'te' ? 'మీ ప్రణాళిక' : 'Plan'}>
        <Card>
          <Text style={textStyles.body}>
            {selectedLanguage === 'te'
              ? 'ఈ ఖాతాకు నిర్ధారించిన ప్రణాళిక లేదు.'
              : 'No verified plan is available for this account.'}
          </Text>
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
  const showStructuredEnglish =
    selectedLanguage === 'en' && Boolean(bundle.hasStructuredCarePlan);
  const patientWarnings = bundle.warnings.filter((warning) => warning.diagnostic !== true);
  const activityItems = [...(bundle.activity ?? []), ...bundle.lifestyleAdvice];
  const otherAdvice = bundle.otherAdvice ?? [];
  const allergies = bundle.allergies ?? [];
  const restrictions = bundle.restrictions ?? [];
  const conditionOnDischarge = bundle.conditionOnDischarge ?? [];

  return (
    <PatientScreen title={heading} subtitle={subheading}>
      {!showStructuredEnglish ? (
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
          {bundle.diagnosisSummary.text ? (
            <Card>
              <Text style={styles.sourceLabel}>Diagnosis</Text>
              <Text style={textStyles.body}>{bundle.diagnosisSummary.text}</Text>
            </Card>
          ) : null}

          {bundle.medications.length > 0 ? (
            <Card>
              <SectionTitle>Your medicines</SectionTitle>
              {bundle.medications.map((medicine, index) => {
                const duration =
                  medicine.duration_text ??
                  (medicine.duration_days !== null ? `For ${medicine.duration_days} days` : null);
                const foodGuidance =
                  medicine.with_food === true
                    ? 'Take with food'
                    : medicine.with_food === false
                      ? 'Take without food'
                      : null;
                const dateWindow =
                  medicine.start_date && medicine.end_date
                    ? `${medicine.start_date} to ${medicine.end_date}`
                    : medicine.start_date
                      ? `From ${medicine.start_date}`
                      : null;
                return (
                  <View
                    key={`${index}-${medicine.name}-${medicine.source_quote}`}
                    style={[styles.item, index > 0 && styles.itemDivided]}
                  >
                    <Text style={textStyles.medicineName}>{medicine.name}</Text>
                    {medicine.plain_language_purpose ? (
                      <Text style={textStyles.muted}>{medicine.plain_language_purpose}</Text>
                    ) : null}
                    {[medicine.dose, medicine.route, medicine.frequency].filter(Boolean).length ? (
                      <Text style={textStyles.body}>
                        {[medicine.dose, medicine.route, medicine.frequency].filter(Boolean).join(' · ')}
                      </Text>
                    ) : null}
                    {medicine.explicit_times?.length ? (
                      <Text style={textStyles.muted}>
                        Explicit times: {medicine.explicit_times.join(', ')}
                      </Text>
                    ) : null}
                    {duration ? <Text style={textStyles.muted}>{duration}</Text> : null}
                    {dateWindow ? <Text style={textStyles.muted}>{dateWindow}</Text> : null}
                    {foodGuidance ? <Text style={textStyles.muted}>{foodGuidance}</Text> : null}
                  </View>
                );
              })}
            </Card>
          ) : null}

          {allergies.length > 0 ? (
            <Card>
              <SectionTitle>Allergies</SectionTitle>
              {allergies.map((item, index) => (
                <Text key={`${index}-${item.text}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {restrictions.length > 0 ? (
            <Card>
              <SectionTitle>Restrictions</SectionTitle>
              {restrictions.map((item, index) => (
                <Text key={`${index}-${item.text}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {bundle.stopMedicines.length > 0 ? (
            <Card>
              <SectionTitle>Medicines to stop</SectionTitle>
              {bundle.stopMedicines.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
                  {item.text || item.source_quote}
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

          {patientWarnings.length > 0 ? (
            <View style={styles.warningCard}>
              <Text style={styles.warningLabel}>When to get help</Text>
              {patientWarnings.map((warning, index) => (
                <Text key={`${index}-${warning.source_quote}`} style={textStyles.body}>
                  {warning.text}
                </Text>
              ))}
            </View>
          ) : null}

          {bundle.followUps.length > 0 ? (
            <Card>
              <SectionTitle>Follow-up</SectionTitle>
              {bundle.followUps.map((followUp, index) => (
                <View
                  key={`${index}-${followUp.source_quote}`}
                  style={[styles.followUpItem, index > 0 && styles.itemDivided]}
                >
                  <Text style={textStyles.body}>
                    {[followUp.when, followUp.instruction].filter(Boolean).join(' · ')}
                  </Text>
                  {followUp.bring && followUp.bring.length > 0 ? (
                    <Text style={textStyles.muted}>
                      Bring: {followUp.bring.join(', ')}
                    </Text>
                  ) : null}
                </View>
              ))}
            </Card>
          ) : null}

          {bundle.woundCare.length > 0 ? (
            <Card>
              <SectionTitle>Wound care</SectionTitle>
              {bundle.woundCare.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {bundle.diet.length > 0 ? (
            <Card>
              <SectionTitle>Diet</SectionTitle>
              {bundle.diet.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {activityItems.length > 0 ? (
            <Card>
              <SectionTitle>Activity &amp; lifestyle</SectionTitle>
              {activityItems.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {bundle.instructions.length > 0 ? (
            <Card>
              <SectionTitle>General instructions</SectionTitle>
              {bundle.instructions.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {otherAdvice.length > 0 ? (
            <Card>
              <SectionTitle>Other advice</SectionTitle>
              {otherAdvice.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
                  {item.text}
                </Text>
              ))}
            </Card>
          ) : null}

          {conditionOnDischarge.length > 0 ? (
            <Card>
              <SectionTitle>Condition on discharge</SectionTitle>
              {conditionOnDischarge.map((item, index) => (
                <Text key={`${index}-${item.source_quote}`} style={textStyles.body}>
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
  followUpItem: {
    gap: space.x1,
    paddingTop: space.x2,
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
