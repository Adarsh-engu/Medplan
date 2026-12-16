import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import * as Speech from 'expo-speech';

import {
  Card,
  colors,
  PatientScreen,
  PlanHeld,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';
import { cleanSpeechParagraphs } from '@/speechText';
import { fonts } from '@/theme';

export default function VoiceScreen() {
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();
  const [speaking, setSpeaking] = useState(false);

  useEffect(() => () => {
    void Speech.stop();
  }, []);

  if (!bundle) {
    return (
      <PatientScreen title="Voice">
        <Card>
          <Text style={textStyles.body}>No plan to display.</Text>
        </Card>
      </PatientScreen>
    );
  }
  const localizedPlan = planTextInLanguage(bundle, selectedLanguage);
  const paragraphs = cleanSpeechParagraphs(localizedPlan ?? '');

  const speak = () => {
    if (!paragraphs.length) return;
    setSpeaking(true);
    const speakParagraph = (index: number) => {
      if (index >= paragraphs.length) {
        setSpeaking(false);
        return;
      }
      Speech.speak(paragraphs[index], {
        language: selectedLanguage === 'te' ? 'te-IN' : 'en-US',
        onDone: () => speakParagraph(index + 1),
        onStopped: () => setSpeaking(false),
        onError: () => setSpeaking(false),
      });
    };
    speakParagraph(0);
  };

  const stop = () => {
    void Speech.stop().then(() => setSpeaking(false));
  };

  if (!bundle.review.verified) {
    return <PlanHeld bundle={bundle} />;
  }

  return (
    <PatientScreen
      title={selectedLanguage === 'te' ? 'వినండి' : 'Listen'}
      subtitle={
        selectedLanguage === 'te'
          ? 'మీ ప్రణాళికను శబ్దంగా వినండి'
          : 'Listen to your care plan'
      }
    >
      <Card>
        <SectionTitle>{selectedLanguage === 'te' ? 'మీ ప్రణాళిక' : 'Your plan'}</SectionTitle>
        {paragraphs.length ? (
          <Text style={textStyles.body}>{localizedPlan}</Text>
        ) : (
          <Text style={textStyles.body}>
            ఈ బండిల్‌లో తెలుగు ప్రణాళిక లేదు. Englishలో చూపించడానికి English ఎంచుకోండి.
          </Text>
        )}
      </Card>
      {paragraphs.length ? (
        <Pressable
          accessibilityRole="button"
          onPress={speaking ? stop : speak}
          style={styles.button}
        >
          <Text style={styles.buttonText}>
            {speaking
              ? selectedLanguage === 'te' ? 'ఆపండి' : 'Stop'
              : selectedLanguage === 'te' ? 'చదివి వినిపించండి' : 'Read aloud'}
          </Text>
        </Pressable>
      ) : null}
      <Text style={textStyles.muted}>
        {selectedLanguage === 'te'
          ? 'మీ పరికరంలోని స్వర సదుపాయం ఉపయోగించబడుతుంది.'
          : 'Uses the voice available on your device.'}
      </Text>
    </PatientScreen>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    paddingVertical: 15,
    borderRadius: 2,
    backgroundColor: colors.accent,
  },
  buttonText: {
    color: colors.onAccent,
    fontFamily: fonts.sans,
    fontSize: 16,
    fontWeight: '600',
  },
});
