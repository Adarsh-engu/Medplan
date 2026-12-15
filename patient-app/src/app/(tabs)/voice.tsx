import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import * as Speech from 'expo-speech';

import {
  Card,
  colors,
  PatientScreen,
  ReviewPending,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import { useCurrentPatientBundle } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';

export default function VoiceScreen() {
  const { currentUser, reviews } = useSession();
  const bundle = useCurrentPatientBundle();
  const [speaking, setSpeaking] = useState(false);

  useEffect(() => () => {
    void Speech.stop();
  }, []);

  if (!bundle) {
    return (
      <PatientScreen title="Voice">
        <Card>
          <Text style={textStyles.body}>No patient plan is selected.</Text>
        </Card>
      </PatientScreen>
    );
  }
  const review = reviews[bundle.id];

  const speak = () => {
    setSpeaking(true);
    Speech.speak(bundle.patientText, {
      language: bundle.language === 'te' ? 'te-IN' : 'en-US',
      onDone: () => setSpeaking(false),
      onStopped: () => setSpeaking(false),
      onError: () => setSpeaking(false),
    });
  };

  const stop = () => {
    void Speech.stop().then(() => setSpeaking(false));
  };

  if (!bundle.review.verified && !review && currentUser?.role === 'patient') {
    return <ReviewPending bundle={bundle} />;
  }

  return (
    <PatientScreen
      title={bundle.language === 'te' ? 'వినండి' : 'Listen'}
      subtitle={bundle.language === 'te' ? 'మీ ప్రణాళికను శబ్దంగా వినండి' : 'Listen to your care plan'}
    >
      <Card>
        <SectionTitle>{bundle.language === 'te' ? 'మీ ప్రణాళిక' : 'Your plan'}</SectionTitle>
        <Text style={textStyles.body}>{bundle.patientText}</Text>
      </Card>
      <Pressable
        accessibilityRole="button"
        onPress={speaking ? stop : speak}
        style={styles.button}
      >
        <Text style={styles.buttonText}>
          {speaking
            ? bundle.language === 'te' ? 'ఆపండి' : 'Stop'
            : bundle.language === 'te' ? 'చదివి వినిపించండి' : 'Read aloud'}
        </Text>
      </Pressable>
      <Text style={textStyles.muted}>
        {bundle.language === 'te'
          ? 'మీ పరికరంలోని స్వర సదుపాయం ఉపయోగించబడుతుంది.'
          : 'Uses the voice available on your device.'}
      </Text>
    </PatientScreen>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    padding: 15,
    borderRadius: 12,
    backgroundColor: colors.accent,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
});
