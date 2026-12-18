import { File, Paths } from 'expo-file-system';
import { useState } from 'react';
import { Platform, StyleSheet, Text, View } from 'react-native';

import {
  AlertBanner,
  Card,
  Eyebrow,
  PatientScreen,
  PlanHeld,
  PrimaryButton,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import { ScheduleSlots } from '@/components/ScheduleSlots';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { colors, fonts, space } from '@/theme';

export default function FridgeSheetScreen() {
  const bundle = useCurrentPatientBundle();
  const language = useCurrentPatientLanguage();
  const telugu = language === 'te';
  const [pdfError, setPdfError] = useState('');
  if (!bundle) {
    return (
      <PatientScreen title={telugu ? 'ఫ్రిజ్ షీట్' : 'Fridge sheet'}>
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
  const generatedPdf = bundle.fridgePdf?.startsWith('data:application/pdf;base64,')
    ? bundle.fridgePdf.split(',')[1] : undefined;
  const fridge = bundle.fridgeSheet;
  const openPdf = () => {
    if (!generatedPdf) return;
    setPdfError('');
    void openGeneratedPdf(bundle.id, generatedPdf).catch(() => {
      setPdfError(telugu ? 'ఈ పరికరంలో PDF తెరవలేకపోయాం.' : 'Could not open the PDF on this device.');
    });
  };

  return (
    <PatientScreen
      title={telugu ? 'ఫ్రిజ్ షీట్' : 'Fridge sheet'}
      subtitle={fridge.diagnosis}
    >
      {generatedPdf ? (
        <Card tone="accent">
          <Eyebrow tone="accent" script={telugu ? 'te' : undefined}>{telugu ? 'ముద్రణ' : 'Print'}</Eyebrow>
          <SectionTitle script={telugu ? 'te' : undefined}>{telugu ? 'ఫ్రిజ్ షీట్ PDF' : 'Fridge sheet PDF'}</SectionTitle>
          <Text style={telugu ? textStyles.bodyTe : textStyles.muted}>
            {telugu
              ? 'ఫ్రిజ్ మీద పెట్టడానికి లేదా ముద్రించడానికి ఈ పేజీని తెరవండి.'
              : 'Open this page to keep on the fridge or to print.'}
          </Text>
          <PrimaryButton
            label={telugu ? 'PDF తెరవండి' : 'Open fridge sheet PDF'}
            onPress={openPdf}
          />
          {pdfError ? <AlertBanner>{pdfError}</AlertBanner> : null}
        </Card>
      ) : null}

      {fridge.medicines.length ? (
        <Card>
          <SectionTitle script={telugu && !fridge.title ? 'te' : undefined}>
            {fridge.title || (telugu ? 'మందుల షెడ్యూల్' : 'Medicine schedule')}
          </SectionTitle>
          {fridge.medicines.map((medicine, index) => (
            <View
              key={`${medicine.medicine}-${medicine.frequency}-${index}`}
              style={[styles.medicine, index > 0 && styles.divided]}
            >
              <Text style={textStyles.medicineName}>{medicine.medicine}</Text>
              <Fact label={telugu ? 'మోతాదు' : 'Dose'} value={medicine.dose} telugu={telugu} />
              <Fact label={telugu ? 'ఎంత తరచుగా' : 'How often'} value={medicine.frequency} telugu={telugu} />
              <Fact label={telugu ? 'ఎంతకాలం' : 'Duration'} value={medicine.duration} telugu={telugu} />
              {medicine.slots ? <ScheduleSlots slots={medicine.slots} language={language} /> : null}
            </View>
          ))}
        </Card>
      ) : null}

      {fridge.stopMedicines.length ? (
        <Card tone="notice">
          <Eyebrow tone="pending" script={telugu ? 'te' : undefined}>{telugu ? 'ఆపండి' : 'Stop'}</Eyebrow>
          <SectionTitle script={telugu ? 'te' : undefined}>{telugu ? 'ఆపాల్సిన మందులు' : 'Medicines to stop'}</SectionTitle>
          {fridge.stopMedicines.map((item, index) => (
            <Text key={`${index}-${item.source_quote}`} selectable style={textStyles.body}>
              {item.text}
            </Text>
          ))}
        </Card>
      ) : null}

      {fridge.continuePreviousMedications ? (
        <Card tone="accent">
          <SectionTitle script={telugu ? 'te' : undefined}>
            {telugu ? 'కొనసాగించాల్సిన మందులు' : 'Continue previous medicines'}
          </SectionTitle>
          <Text selectable style={telugu ? textStyles.bodyTe : textStyles.body}>
            {telugu
              ? 'ఇంతకు ముందు నుంచి వాడుతున్న మందులను అలాగే కొనసాగించండి.'
              : 'Continue the medicines you were already taking as before.'}
          </Text>
        </Card>
      ) : null}

      {fridge.warnings.length ? (
        <Card tone="warning">
          <Eyebrow tone="alert" script={telugu ? 'te' : undefined}>{telugu ? 'ముఖ్యం' : 'Important'}</Eyebrow>
          <SectionTitle script={telugu ? 'te' : undefined}>{telugu ? 'ఎప్పుడు సహాయం కావాలి' : 'When to get help'}</SectionTitle>
          {fridge.warnings.map((warning, index) => (
            <Text key={`${index}-${warning}`} selectable style={textStyles.body}>
              {warning}
            </Text>
          ))}
        </Card>
      ) : null}

      {fridge.followUps.length ? (
        <Card>
          <SectionTitle script={telugu ? 'te' : undefined}>{telugu ? 'తర్వాతి సందర్శన' : 'Next visit'}</SectionTitle>
          {fridge.followUps.map((followUp, index) => (
            <Text key={`${index}-${followUp.source_quote}`} selectable style={textStyles.body}>
              {[followUp.when, followUp.instruction].filter(Boolean).join(' · ')}
            </Text>
          ))}
        </Card>
      ) : null}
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

const styles = StyleSheet.create({
  medicine: {
    gap: space.x2,
  },
  divided: {
    borderTopWidth: 1,
    borderTopColor: colors.rule,
    paddingTop: space.x3,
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
});
