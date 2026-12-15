import { Card, PatientScreen, ReviewPending, SectionTitle, textStyles } from '@/components/PatientScreen';
import { useCurrentPatientBundle } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';
import { Text, View } from 'react-native';

export default function FridgeSheetScreen() {
  const { currentUser, reviews } = useSession();
  const bundle = useCurrentPatientBundle();
  if (!bundle) {
    return (
      <PatientScreen title="Fridge sheet">
        <Card>
          <Text style={textStyles.body}>No patient plan is selected.</Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified && !reviews[bundle.id] && currentUser?.role === 'patient') {
    return <ReviewPending bundle={bundle} />;
  }
  const fridge = bundle.fridgeSheet;

  return (
    <PatientScreen title={fridge.title} subtitle={fridge.diagnosis}>
      <Card>
        <SectionTitle>Medicine schedule</SectionTitle>
        {fridge.medicines.map((medicine) => (
          <View key={`${medicine.medicine}-${medicine.frequency}`} style={{ gap: 4 }}>
            <Text style={textStyles.medicineName}>{medicine.medicine}</Text>
            <Text style={textStyles.body}>
              {[medicine.dose, medicine.frequency, medicine.duration].filter(Boolean).join(' · ')}
            </Text>
          </View>
        ))}
      </Card>

      {fridge.stopMedicines.length ? (
        <Card>
          <SectionTitle>Medicines to stop</SectionTitle>
          {fridge.stopMedicines.map((item) => (
            <Text key={item.source_quote} style={textStyles.body}>
              {item.text}
            </Text>
          ))}
        </Card>
      ) : null}

      {fridge.continuePreviousMedications ? (
        <Card>
          <SectionTitle>Continue previous medicines</SectionTitle>
          <Text style={textStyles.body}>Continue the medicines you were already taking as before.</Text>
        </Card>
      ) : null}

      {fridge.warnings.length ? (
        <Card>
          <SectionTitle>When to get help</SectionTitle>
          {fridge.warnings.map((warning) => (
            <Text key={warning} style={textStyles.body}>
              {warning}
            </Text>
          ))}
        </Card>
      ) : null}

      {fridge.followUps.length ? (
        <Card>
          <SectionTitle>Next visit</SectionTitle>
          {fridge.followUps.map((followUp) => (
            <Text key={followUp.source_quote} style={textStyles.body}>
              {[followUp.when, followUp.instruction].filter(Boolean).join(' · ')}
            </Text>
          ))}
        </Card>
      ) : null}
    </PatientScreen>
  );
}
