import { Card, PatientScreen, ReviewPending, SectionTitle, textStyles } from '@/components/PatientScreen';
import plans from '@/data/plans';
import { useSession } from '@/state/SessionContext';
import { Text, View } from 'react-native';

const columns = [
  ['morning', 'Morning'],
  ['afternoon', 'Afternoon'],
  ['night', 'Night'],
  ['asNeeded', 'As needed'],
] as const;

export default function TimetableScreen() {
  const { currentUser, reviews } = useSession();
  const bundle = plans[currentUser?.dataId ?? 'patient-a'];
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
        bundle.timetable.map((entry) => (
          <Card key={`${entry.medicine}-${entry.frequency}`}>
            <SectionTitle>{entry.medicine}</SectionTitle>
            <Text style={textStyles.body}>
              {[entry.dose, entry.frequency, entry.duration].filter(Boolean).join(' · ')}
            </Text>
            {entry.slots ? (
              <View style={{ gap: 8 }}>
                {columns.map(([key, label]) => {
                  const dose = entry.slots?.[key];
                  if (!dose) return null;
                  return (
                    <View key={key} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                      <Text style={textStyles.muted}>{label}</Text>
                      <Text style={textStyles.body}>{dose}</Text>
                    </View>
                  );
                })}
              </View>
            ) : (
              <Text style={textStyles.muted}>
                Follow the directions shown in your plan.
              </Text>
            )}
          </Card>
        ))
      )}
    </PatientScreen>
  );
}
