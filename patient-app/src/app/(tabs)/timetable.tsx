import { Platform, StyleSheet, Text, View } from 'react-native';

import { Card, PatientScreen, ReviewPending, SectionTitle, colors, textStyles } from '@/components/PatientScreen';
import { useCurrentPatientBundle } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';
import { fonts, label, sizes, space } from '@/theme';

const columns = [
  ['morning', 'Morning'],
  ['afternoon', 'Afternoon'],
  ['night', 'Night'],
  ['asNeeded', 'As needed'],
] as const;

export default function TimetableScreen() {
  const { currentUser, reviews } = useSession();
  const bundle = useCurrentPatientBundle();
  if (!bundle) {
    return (
      <PatientScreen title="Timetable">
        <Card>
          <Text style={textStyles.body}>No plan to display.</Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified && !reviews[bundle.id] && currentUser?.role === 'patient') {
    return <ReviewPending bundle={bundle} />;
  }

  return (
    <PatientScreen
      title={bundle.language === 'te' ? 'మందుల సమయాలు' : 'Medicine timetable'}
      subtitle={bundle.language === 'te' ? 'మీ ప్రణాళికలోని సమయాలు' : 'Times from your care plan'}
    >
      {bundle.timetable.length === 0 ? (
        <Card>
          <Text style={textStyles.body}>No medicine schedule is included in this plan.</Text>
        </Card>
      ) : (
        bundle.timetable.map((entry, index) => (
          <View key={`${entry.medicine}-${entry.frequency}`} style={styles.entry}>
            <View style={styles.entryHead}>
              <Text style={styles.number}>{String(index + 1).padStart(2, '0')}</Text>
              <Text style={styles.medicine}>{entry.medicine}</Text>
            </View>
            <Text style={styles.dose}>
              {[entry.dose, entry.frequency, entry.duration].filter(Boolean).join(' · ')}
            </Text>
            {entry.slots ? (
              <View style={styles.slots}>
                {columns.map(([key, columnLabel]) => {
                  const dose = entry.slots?.[key];
                  if (!dose) return null;
                  return (
                    <View key={key} style={styles.slotRow}>
                      <Text style={styles.slotLabel}>{columnLabel}</Text>
                      <Text style={styles.slotDose}>{dose}</Text>
                    </View>
                  );
                })}
              </View>
            ) : (
              <Text style={textStyles.muted}>Follow the directions shown in your plan.</Text>
            )}
          </View>
        ))
      )}
      <Text style={styles.footnote}>
        One row per medicine. Empty times mean no dose at that time.
      </Text>
    </PatientScreen>
  );
}

const styles = StyleSheet.create({
  entry: {
    gap: space.x2,
    padding: space.x4,
    borderWidth: 1,
    borderColor: colors.rule,
    borderRadius: 2,
    backgroundColor: colors.surface,
  },
  entryHead: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: space.x2,
  },
  number: {
    color: colors.muted,
    fontFamily: fonts.mono,
    fontSize: sizes.micro,
  },
  medicine: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: 20,
    lineHeight: 25,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    flexShrink: 1,
  },
  dose: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.small,
    lineHeight: 20,
    paddingBottom: space.x1,
  },
  slots: {
    borderTopWidth: 1,
    borderTopColor: colors.rule,
  },
  slotRow: {
    flexDirection: 'row',
    alignItems: 'baseline',
    justifyContent: 'space-between',
    paddingVertical: space.x2,
    borderBottomWidth: 1,
    borderBottomColor: colors.rule,
  },
  slotLabel: {
    ...label,
    color: colors.inkSoft,
  },
  slotDose: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.reading + 1,
    fontWeight: Platform.OS === 'android' ? '700' : '600',
    fontVariant: ['tabular-nums'],
  },
  footnote: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: 12,
    lineHeight: 18,
  },
});
