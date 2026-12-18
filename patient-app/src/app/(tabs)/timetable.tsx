import { Platform, StyleSheet, Text, View } from 'react-native';

import { Card, PatientScreen, PlanHeld, colors, textStyles } from '@/components/PatientScreen';
import { ScheduleSlots } from '@/components/ScheduleSlots';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { fonts, space } from '@/theme';

export default function TimetableScreen() {
  const bundle = useCurrentPatientBundle();
  const language = useCurrentPatientLanguage();
  const telugu = language === 'te';

  if (!bundle) {
    return (
      <PatientScreen title={telugu ? 'మందుల సమయాలు' : 'Timetable'}>
        <Card>
          <Text style={telugu ? textStyles.bodyTe : textStyles.body}>
            {telugu ? 'చూపించడానికి ప్రణాళిక లేదు.' : 'No plan to display.'}
          </Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified) {
    return <PlanHeld bundle={bundle} />;
  }

  return (
    <PatientScreen
      title={telugu ? 'మందుల సమయాలు' : 'Medicine timetable'}
      subtitle={telugu ? 'మీ ప్రణాళికలోని సమయాలు' : 'Times from your care plan'}
    >
      {bundle.timetable.length === 0 ? (
        <Card>
          <Text style={telugu ? textStyles.bodyTe : textStyles.body}>
            {telugu
              ? 'ఈ ప్రణాళికలో మందుల షెడ్యూల్ లేదు.'
              : 'No medicine schedule is included in this plan.'}
          </Text>
        </Card>
      ) : (
        bundle.timetable.map((entry, index) => (
          <View key={`${entry.medicine}-${entry.frequency}-${index}`} style={styles.entry}>
            <View style={styles.entryHead}>
              <Text style={styles.number}>{String(index + 1).padStart(2, '0')}</Text>
              <Text style={styles.medicine}>{entry.medicine}</Text>
            </View>
            <View style={styles.facts}>
              <Fact label={telugu ? 'మోతాదు' : 'Dose'} value={entry.dose} telugu={telugu} />
              <Fact label={telugu ? 'ఎంత తరచుగా' : 'How often'} value={entry.frequency} telugu={telugu} />
              <Fact label={telugu ? 'ఎంతకాలం' : 'Duration'} value={entry.duration} telugu={telugu} />
            </View>
            {entry.slots ? (
              <ScheduleSlots slots={entry.slots} language={language} />
            ) : (
              <Text style={telugu ? styles.noteTe : textStyles.muted}>
                {telugu
                  ? 'మీ ప్రణాళికలో ఉన్న సూచనలను అనుసరించండి.'
                  : 'Follow the directions shown in your plan.'}
              </Text>
            )}
          </View>
        ))
      )}
      <Text style={[styles.footnote, telugu && styles.noteTe]}>
        {telugu
          ? 'సమయాలు చూపించడానికి మాత్రమే. మీ ప్రిస్క్రిప్షన్‌లోని మాటలే నిర్ణయం.'
          : 'Times are a display aid. The prescription’s own wording is what to follow.'}
      </Text>
    </PatientScreen>
  );
}

function Fact({
  label,
  value,
  telugu,
}: {
  label: string;
  value: string;
  telugu: boolean;
}) {
  const text = value.trim();
  if (!text) return null;
  return (
    <View style={styles.fact}>
      <Text style={[styles.factLabel, telugu && styles.factLabelTe]}>{label}</Text>
      <Text selectable style={styles.factValue}>{text}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  entry: {
    gap: space.x3,
    padding: space.x4,
    borderWidth: 1,
    borderColor: 'rgba(15, 92, 69, 0.10)',
    borderRadius: 16,
    backgroundColor: colors.surface,
  },
  entryHead: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: space.x2,
  },
  number: {
    color: colors.accent,
    fontFamily: fonts.mono,
    fontSize: 12,
    lineHeight: 24,
    fontWeight: '600',
  },
  medicine: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 20,
    lineHeight: 26,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    flexShrink: 1,
  },
  facts: {
    gap: space.x2,
  },
  fact: {
    gap: 2,
  },
  factLabel: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: 11,
    fontWeight: '600',
    letterSpacing: 0.8,
    textTransform: 'uppercase',
  },
  factLabelTe: {
    letterSpacing: 0,
    textTransform: 'none',
    fontSize: 13,
    fontFamily: fonts.telugu,
  },
  factValue: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 16,
    lineHeight: 22,
  },
  footnote: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: 13,
    lineHeight: 20,
  },
  noteTe: {
    color: colors.muted,
    fontFamily: fonts.telugu,
    fontSize: 15,
    lineHeight: 26,
  },
});
