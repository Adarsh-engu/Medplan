import { StyleSheet, Text, View } from 'react-native';

import {
  Card,
  colors,
  Eyebrow,
  PatientScreen,
  PlanHeld,
  SectionTitle,
  textStyles,
  VerifiedMark,
} from '@/components/PatientScreen';
import { useSession } from '@/state/SessionContext';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';
import { fonts, radius, space } from '@/theme';
import type { FollowUp, QuotedText } from '@/types/carePlan';

export default function PlanScreen() {
  const { accounts, currentPatientId } = useSession();
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();
  const account = accounts.find((patient) => patient.dataId === currentPatientId);
  const telugu = selectedLanguage === 'te';

  if (!bundle) {
    return (
      <PatientScreen title={telugu ? 'ప్రణాళిక' : 'Plan'}>
        <Card>
          <Text style={telugu ? textStyles.bodyTe : textStyles.body}>
            {telugu
              ? 'ఈ ఖాతాకు ధృవీకరించిన ప్రణాళిక లేదు.'
              : 'No verified plan is available for this account.'}
          </Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified) {
    return <PlanHeld bundle={bundle} />;
  }

  const heading = telugu ? 'మీ ప్రణాళిక' : 'Your plan';
  const subheading = telugu
    ? 'డిశ్చార్జ్ తర్వాత మీ సంరక్షణ ప్రణాళిక'
    : 'Your discharge care plan';
  const localizedPlan = planTextInLanguage(bundle, selectedLanguage);
  const showGeneratedPlan = account?.generation?.status === 'ready';
  const showDocument = telugu || showGeneratedPlan;

  return (
    <PatientScreen title={heading} subtitle={subheading}>
      {bundle.review.verified ? (
        <View style={styles.verifiedRow}>
          <VerifiedMark />
          <Text style={[styles.verifiedText, telugu && styles.verifiedTextTe]}>
            {telugu ? 'ధృవీకరించిన ప్రణాళిక' : 'Verified plan'}
          </Text>
        </View>
      ) : null}
      {showDocument ? (
        localizedPlan ? (
          <Card>
            <Eyebrow tone="accent">{telugu ? 'తెలుగు' : 'English'}</Eyebrow>
            <Text selectable style={telugu ? textStyles.bodyTe : textStyles.body}>
              {localizedPlan}
            </Text>
          </Card>
        ) : (
          <Card tone="notice">
            <Text style={textStyles.bodyTe}>
              ఈ బండిల్‌లో తెలుగు ప్రణాళిక లేదు. Englishలో చూపించడానికి English ఎంచుకోండి.
            </Text>
          </Card>
        )
      ) : (
        <>
          <Card>
            <Eyebrow>Diagnosis</Eyebrow>
            <Text selectable style={textStyles.body}>{bundle.diagnosisSummary.text}</Text>
          </Card>

          {bundle.medications.length > 0 ? (
            <Card>
              <SectionTitle>Your medicines</SectionTitle>
              {bundle.medications.map((medicine, index) => (
                <View
                  key={`${medicine.name}-${medicine.source_quote}`}
                  style={[styles.item, index > 0 && styles.itemDivided]}
                >
                  <Text style={textStyles.medicineName}>{medicine.name}</Text>
                  {medicine.plain_language_purpose ? (
                    <Text style={textStyles.muted}>{medicine.plain_language_purpose}</Text>
                  ) : null}
                  <Fact label="Dose" value={medicine.dose} />
                  <Fact label="How to take" value={medicine.route} />
                  <Fact label="How often" value={medicine.frequency} />
                  <Fact
                    label="Food"
                    value={
                      medicine.with_food === true
                        ? 'With food'
                        : medicine.with_food === false
                          ? 'Without food'
                          : null
                    }
                  />
                  <Fact
                    label="Duration"
                    value={
                      medicine.duration_text ??
                      (medicine.duration_days != null ? `${medicine.duration_days} days` : null)
                    }
                  />
                </View>
              ))}
            </Card>
          ) : null}

          {bundle.stopMedicines.length > 0 ? (
            <Card tone="notice">
              <Eyebrow tone="pending">Stop</Eyebrow>
              <SectionTitle>Medicines to stop</SectionTitle>
              <QuotedLines items={bundle.stopMedicines} />
            </Card>
          ) : null}

          {bundle.continuePreviousMedications ? (
            <Card tone="accent">
              <SectionTitle>Previous medicines</SectionTitle>
              <Text selectable style={textStyles.body}>
                Continue the medicines you were already taking as before.
              </Text>
            </Card>
          ) : null}

          {bundle.warnings.length > 0 ? (
            <Card tone="warning">
              <Eyebrow tone="alert">Important</Eyebrow>
              <SectionTitle>When to get help</SectionTitle>
              <QuotedLines items={bundle.warnings} />
            </Card>
          ) : null}

          {bundle.followUps.length > 0 ? (
            <Card>
              <SectionTitle>Follow-up</SectionTitle>
              {bundle.followUps.map((followUp, index) => (
                <FollowUpBlock key={`${index}-${followUp.source_quote}`} followUp={followUp} divided={index > 0} />
              ))}
            </Card>
          ) : null}

          {bundle.woundCare.length > 0 ? (
            <Card>
              <SectionTitle>Wound care</SectionTitle>
              <QuotedLines items={bundle.woundCare} />
            </Card>
          ) : null}

          {bundle.instructions.length > 0 ? (
            <Card>
              <SectionTitle>Daily instructions</SectionTitle>
              <QuotedLines items={bundle.instructions} />
            </Card>
          ) : null}

          {bundle.diet.length > 0 ? (
            <Card>
              <SectionTitle>Diet</SectionTitle>
              <QuotedLines items={bundle.diet} />
            </Card>
          ) : null}

          {bundle.lifestyleAdvice.length > 0 ? (
            <Card>
              <SectionTitle>Lifestyle</SectionTitle>
              <QuotedLines items={bundle.lifestyleAdvice} />
            </Card>
          ) : null}
        </>
      )}
    </PatientScreen>
  );
}

function Fact({ label, value }: { label: string; value: string | null | undefined }) {
  const text = value?.trim();
  if (!text) return null;
  return (
    <View style={styles.fact}>
      <Text style={styles.factLabel}>{label}</Text>
      <Text selectable style={styles.factValue}>{text}</Text>
    </View>
  );
}

function QuotedLines({ items }: { items: QuotedText[] }) {
  return items.map((item, index) => (
    <Text
      selectable
      key={`${index}-${item.source_quote}`}
      style={[textStyles.body, index > 0 && styles.lineDivided]}
    >
      {item.text}
    </Text>
  ));
}

function FollowUpBlock({ followUp, divided }: { followUp: FollowUp; divided: boolean }) {
  const when = followUp.when?.trim();
  const instruction = followUp.instruction.trim();
  const showWhen = !!when && !instruction.toLowerCase().includes(when.toLowerCase());
  return (
    <View style={divided ? styles.lineDivided : undefined}>
      {showWhen ? <Text style={styles.factLabel}>{when}</Text> : null}
      <Text selectable style={textStyles.body}>{followUp.instruction}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  verifiedRow: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: space.x2,
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: radius.pill,
    backgroundColor: colors.accentSoft,
    borderWidth: 1,
    borderColor: colors.accentLine,
  },
  verifiedText: {
    color: colors.accent,
    fontFamily: fonts.sans,
    fontSize: 13,
    fontWeight: '600',
  },
  verifiedTextTe: {
    fontFamily: fonts.telugu,
    fontSize: 14,
    lineHeight: 22,
  },
  item: {
    gap: space.x2,
  },
  itemDivided: {
    borderTopWidth: 1,
    borderTopColor: colors.rule,
    paddingTop: space.x3,
  },
  lineDivided: {
    borderTopWidth: 1,
    borderTopColor: colors.rule,
    paddingTop: space.x3,
  },
  fact: {
    gap: 2,
  },
  factLabel: {
    color: colors.muted,
    fontSize: 11,
    fontWeight: '600',
    letterSpacing: 0.8,
    textTransform: 'uppercase',
  },
  factValue: {
    color: colors.ink,
    fontSize: 16,
    lineHeight: 22,
  },
});
