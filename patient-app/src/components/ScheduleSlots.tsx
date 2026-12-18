import { StyleSheet, Text, View } from 'react-native';

import type { PatientLanguage } from '@/demoAccounts';
import { colors, fonts, radius, sizes, space } from '@/theme';
import type { TimetableEntry } from '@/types/carePlan';

const periods = [
  { key: 'morning', en: 'Morning', te: 'ఉదయం' },
  { key: 'afternoon', en: 'Afternoon', te: 'మధ్యాహ్నం' },
  { key: 'night', en: 'Night', te: 'రాత్రి' },
  { key: 'asNeeded', en: 'As needed', te: 'అవసరమైతే' },
] as const;

const activeTone = {
  morning: { backgroundColor: colors.accentSoft, borderColor: colors.accentLine },
  afternoon: { backgroundColor: colors.pendingSoft, borderColor: colors.pendingLine },
  night: { backgroundColor: '#E7EEEA', borderColor: colors.accentLine },
  asNeeded: { backgroundColor: colors.surface, borderColor: colors.accent },
} as const;

export function ScheduleSlots({
  slots,
  language,
}: {
  slots: NonNullable<TimetableEntry['slots']>;
  language: PatientLanguage;
}) {
  const cells = periods.map((period) => {
    const dose = slots[period.key].trim();
    const active = dose.length > 0;
    return (
      <View
        key={period.key}
        style={[styles.cell, active ? activeTone[period.key] : styles.idle]}
      >
        <Text style={[styles.period, active && styles.periodActive, language === 'te' && styles.periodTe]}>
          {language === 'te' ? period.te : period.en}
        </Text>
        <Text style={[styles.dose, !active && styles.doseIdle]}>
          {active ? dose : '—'}
        </Text>
      </View>
    );
  });

  return (
    <View style={styles.grid}>
      <View style={styles.row}>{cells.slice(0, 2)}</View>
      <View style={styles.row}>{cells.slice(2)}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  grid: {
    gap: space.x2,
  },
  row: {
    flexDirection: 'row',
    gap: space.x2,
  },
  cell: {
    flex: 1,
    gap: 4,
    paddingHorizontal: space.x3,
    paddingVertical: space.x3,
    borderWidth: 1,
    borderRadius: radius.sm,
    minHeight: 72,
    justifyContent: 'space-between',
  },
  idle: {
    backgroundColor: colors.paper,
    borderColor: colors.rule,
  },
  period: {
    color: colors.muted,
    fontFamily: fonts.sans,
    fontSize: sizes.micro,
    fontWeight: '600',
    letterSpacing: 0.6,
    textTransform: 'uppercase',
  },
  periodActive: {
    color: colors.inkSoft,
  },
  periodTe: {
    letterSpacing: 0,
    textTransform: 'none',
    fontSize: 13,
    fontFamily: fonts.telugu,
    lineHeight: 20,
  },
  dose: {
    color: colors.ink,
    fontFamily: fonts.serif,
    fontSize: sizes.reading,
    lineHeight: 22,
    fontWeight: '600',
  },
  doseIdle: {
    color: colors.ruleStrong,
    fontWeight: '500',
  },
});
