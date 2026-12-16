import { File, Paths } from 'expo-file-system';
import { useState } from 'react';
import { Card, PatientScreen, ReviewPending, SectionTitle, textStyles } from '@/components/PatientScreen';
import { useCurrentPatientBundle } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';
import { Platform, Pressable, Text, View } from 'react-native';

export default function FridgeSheetScreen() {
  const { currentUser, reviews } = useSession();
  const bundle = useCurrentPatientBundle();
  const [pdfError, setPdfError] = useState('');
  if (!bundle) {
    return (
      <PatientScreen title="Fridge sheet">
        <Card>
          <Text style={textStyles.body}>No plan to display.</Text>
        </Card>
      </PatientScreen>
    );
  }
  if (!bundle.review.verified && !reviews[bundle.id] && currentUser?.role === 'patient') {
    return <ReviewPending bundle={bundle} />;
  }
  const generatedPdf = bundle.fridgePdf?.startsWith('data:application/pdf;base64,')
    ? bundle.fridgePdf.split(',')[1] : undefined;
  if (generatedPdf) {
    return (
      <PatientScreen title="Fridge sheet">
        <Card>
          <Pressable accessibilityRole="button" onPress={() => {
            setPdfError('');
            void openGeneratedPdf(bundle.id, generatedPdf).catch(() => {
              setPdfError('Could not open the PDF on this device.');
            });
          }}>
            <Text style={textStyles.medicineName}>Open fridge sheet PDF</Text>
          </Pressable>
          {pdfError ? <Text accessibilityLiveRegion="polite" style={textStyles.body}>{pdfError}</Text> : null}
        </Card>
      </PatientScreen>
    );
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

async function openGeneratedPdf(id: string, base64: string) {
  if (Platform.OS === 'web') {
    const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'fridge-sheet.pdf';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
    return;
  }
  const pdf = new File(Paths.cache, `${id}-fridge-sheet.pdf`);
  await pdf.write(base64, { encoding: 'base64' });
  await pdf.preview({ mimeType: 'application/pdf' });
}
