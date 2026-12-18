import { Platform, StyleSheet, Text, View } from 'react-native';

import { Card, PatientScreen, PlanHeld, colors, textStyles } from '@/components/PatientScreen';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import type { PatientLanguage } from '@/demoAccounts';
import {
  partitionTimetable,
  type ClassifiedTimetableEntry,
} from '@/timetableClassification';
import type { TimetableEntry } from '@/types/carePlan';
import { fonts, label, sizes, space } from '@/theme';

const COPY: Record<
  PatientLanguage,
  {
    noPlanTitle: string;
    noPlanBody: string;
    title: string;
    subtitle: string;
    emptySchedule: string;
    explicitHeading: string;
    inferredHeading: string;
    asNeededHeading: string;
    unmappedHeading: string;
    slots: {
      morning: string;
      afternoon: string;
      night: string;
      asNeeded: string;
    };
    inferredHint: string;
    asNeededHint: string;
    unmappedHint: string;
    footnote: string;
  }
> = {
  en: {
    noPlanTitle: 'Timetable',
    noPlanBody: 'No plan to display.',
    title: 'Medicine timetable',
    subtitle: 'Schedule overview from your care plan',
    emptySchedule: 'No medicine schedule is included in this plan.',
    explicitHeading: 'Confirmed schedule times',
    inferredHeading: 'Daily frequency (time of day not specified)',
    asNeededHeading: 'As-needed medicines',
    unmappedHeading: 'Check prescription timing',
    slots: {
      morning: 'Morning',
      afternoon: 'Afternoon',
      night: 'Night',
      asNeeded: 'As needed',
    },
    inferredHint:
      'Time of day was not specified in your prescription. Follow your prescription wording or ask your doctor when to take each dose.',
    asNeededHint:
      'Take only when needed, not on a fixed daily schedule. Follow the wording in your plan.',
    unmappedHint:
      'Follow the prescription wording in your plan or ask your doctor when to take this medicine.',
    footnote: "Times are a display aid; the prescription's own wording is authoritative.",
  },
  te: {
    noPlanTitle: 'మందుల సమయాలు',
    noPlanBody: 'చూపించడానికి ప్రణాళిక లేదు.',
    title: 'మందుల సమయాలు',
    subtitle: 'మీ ప్రణాళికలోని మందుల వివరాలు',
    emptySchedule: 'ఈ ప్రణాళికలో మందుల సమయాల పట్టిక లేదు.',
    explicitHeading: 'నిర్ధారించిన సమయాలు',
    inferredHeading: 'రోజువారీ మోతాదు (సమయం నిర్దిష్టంగా ఇవ్వలేదు)',
    asNeededHeading: 'అవసరమైనప్పుడు తీసుకునే మందులు',
    unmappedHeading: 'ప్రిస్క్రిప్షన్ సమయాన్ని చూడండి',
    slots: {
      morning: 'ఉదయం',
      afternoon: 'మధ్యాహ్నం',
      night: 'రాత్రి',
      asNeeded: 'అవసరమైనప్పుడు',
    },
    inferredHint:
      'మీ ప్రిస్క్రిప్షన్‌లో రోజులో ఏ సమయంలో వేసుకోవాలో నిర్దిష్టంగా ఇవ్వలేదు. ప్రిస్క్రిప్షన్‌లోని సూచనలను పాటించండి లేదా వైద్యుడిని అడగండి.',
    asNeededHint:
      'అవసరమైనప్పుడు మాత్రమే తీసుకోండి; రోజూ నిర్దిష్ట సమయాల్లో కాదు. మీ ప్రణాళికలోని సూచనలను పాటించండి.',
    unmappedHint:
      'మీ ప్రణాళికలోని ప్రిస్క్రిప్షన్ సూచనలను పాటించండి లేదా ఈ మందు ఎప్పుడు వేసుకోవాలో వైద్యుడిని అడగండి.',
    footnote: 'ఈ సమయాలు కేవలం సహాయం కోసం మాత్రమే; ప్రిస్క్రిప్షన్‌లోని సూచనలే ప్రామాణికం.',
  },
};

export default function TimetableScreen() {
  const bundle = useCurrentPatientBundle();
  const language = useCurrentPatientLanguage();
  const copy = COPY[language];

  if (!bundle) {
    return (
      <PatientScreen title={copy.noPlanTitle}>
        <Card>
          <Text style={textStyles.body}>{copy.noPlanBody}</Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified) {
    return <PlanHeld bundle={bundle} />;
  }

  const { explicit, inferred, asNeeded, unmapped } = partitionTimetable(bundle.timetable);

  const renderHeader = (entry: TimetableEntry, index: number) => (
    <>
      <View style={styles.entryHead}>
        <Text style={styles.number}>{String(index + 1).padStart(2, '0')}</Text>
        <Text style={styles.medicine}>{entry.medicine}</Text>
      </View>
      <Text style={styles.dose}>
        {[entry.dose, entry.frequency, entry.duration].filter(Boolean).join(' · ')}
      </Text>
    </>
  );

  const renderSlotRows = (item: ClassifiedTimetableEntry) => (
    <View style={styles.slots}>
      {item.fixedSlotKeys.map((slotKey) => (
        <View key={slotKey} style={styles.slotRow}>
          <Text style={styles.slotLabel}>{copy.slots[slotKey]}</Text>
          <Text style={styles.slotDose}>{item.slots[slotKey]}</Text>
        </View>
      ))}
    </View>
  );

  return (
    <PatientScreen title={copy.title} subtitle={copy.subtitle}>
      {bundle.timetable.length === 0 ? (
        <Card>
          <Text style={textStyles.body}>{copy.emptySchedule}</Text>
        </Card>
      ) : (
        <>
          {explicit.length > 0 ? (
            <View style={styles.group}>
              <Text style={styles.groupHeading}>{copy.explicitHeading}</Text>
              {explicit.map((item) => (
                <View key={item.key} style={styles.entry}>
                  {renderHeader(item.entry, item.index)}
                  {renderSlotRows(item)}
                </View>
              ))}
            </View>
          ) : null}

          {inferred.length > 0 ? (
            <View style={styles.group}>
              <Text style={styles.groupHeading}>{copy.inferredHeading}</Text>
              {inferred.map((item) => (
                <View key={item.key} style={[styles.entry, styles.inferredEntry]}>
                  {renderHeader(item.entry, item.index)}
                  <Text style={textStyles.muted}>{copy.inferredHint}</Text>
                </View>
              ))}
            </View>
          ) : null}

          {asNeeded.length > 0 ? (
            <View style={styles.group}>
              <Text style={styles.asNeededHeading}>{copy.asNeededHeading}</Text>
              {asNeeded.map((item) => (
                <View key={item.key} style={[styles.entry, styles.asNeededEntry]}>
                  {renderHeader(item.entry, item.index)}
                  {item.slots.asNeeded ? (
                    <View style={styles.slots}>
                      <View style={styles.slotRow}>
                        <Text style={styles.asNeededLabel}>{copy.slots.asNeeded}</Text>
                        <Text style={styles.slotDose}>{item.slots.asNeeded}</Text>
                      </View>
                    </View>
                  ) : null}
                  <Text style={textStyles.muted}>{copy.asNeededHint}</Text>
                </View>
              ))}
            </View>
          ) : null}

          {unmapped.length > 0 ? (
            <View style={styles.group}>
              <Text style={styles.groupHeading}>{copy.unmappedHeading}</Text>
              {unmapped.map((item) => (
                <View key={item.key} style={[styles.entry, styles.unmappedEntry]}>
                  {renderHeader(item.entry, item.index)}
                  <Text style={textStyles.muted}>{copy.unmappedHint}</Text>
                </View>
              ))}
            </View>
          ) : null}
        </>
      )}
      <Text style={styles.footnote}>{copy.footnote}</Text>
    </PatientScreen>
  );
}

const styles = StyleSheet.create({
  group: {
    gap: space.x3,
  },
  groupHeading: {
    ...label,
    color: colors.inkSoft,
  },
  asNeededHeading: {
    ...label,
    color: colors.pending,
  },
  entry: {
    gap: space.x2,
    padding: space.x4,
    borderWidth: 1,
    borderColor: colors.rule,
    borderRadius: 2,
    backgroundColor: colors.surface,
  },
  inferredEntry: {
    borderLeftWidth: 4,
    borderLeftColor: colors.ruleStrong,
  },
  asNeededEntry: {
    borderColor: colors.pendingLine,
    borderLeftWidth: 4,
    borderLeftColor: colors.pending,
    backgroundColor: colors.pendingSoft,
  },
  unmappedEntry: {
    borderLeftWidth: 4,
    borderLeftColor: colors.muted,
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
  asNeededLabel: {
    ...label,
    color: colors.pending,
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
