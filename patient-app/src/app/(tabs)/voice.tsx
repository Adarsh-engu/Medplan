import { useEffect, useRef, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import * as Speech from 'expo-speech';

import {
  Card,
  colors,
  PatientScreen,
  PlanHeld,
  PrimaryButton,
  SectionTitle,
  textStyles,
} from '@/components/PatientScreen';
import {
  useCurrentPatientBundle,
  useCurrentPatientLanguage,
} from '@/hooks/useCurrentPatientBundle';
import { planTextInLanguage } from '@/hooks/planLanguage';
import { cleanSpeechParagraphs } from '@/speechText';
import { fonts, radius, space } from '@/theme';

export default function VoiceScreen() {
  const bundle = useCurrentPatientBundle();
  const selectedLanguage = useCurrentPatientLanguage();
  const [speaking, setSpeaking] = useState(false);
  const speechRun = useRef(0);
  const telugu = selectedLanguage === 'te';

  useEffect(() => {
    speechRun.current += 1;
    void Speech.stop();
    setSpeaking(false);
    return () => {
      speechRun.current += 1;
      void Speech.stop();
    };
  }, [selectedLanguage, bundle?.id]);

  if (!bundle) {
    return (
      <PatientScreen title={telugu ? 'వాయిస్' : 'Voice'}>
        <Card>
          <Text style={telugu ? textStyles.bodyTe : textStyles.body}>
            {telugu ? 'చూపించడానికి ప్రణాళిక లేదు.' : 'No plan to display.'}
          </Text>
        </Card>
      </PatientScreen>
    );
  }
  const localizedPlan = planTextInLanguage(bundle, selectedLanguage);
  const paragraphs = cleanSpeechParagraphs(localizedPlan ?? '');

  const speak = () => {
    if (!paragraphs.length || speaking) return;
    const token = speechRun.current + 1;
    speechRun.current = token;
    setSpeaking(true);
    const speakParagraph = (index: number) => {
      if (token !== speechRun.current) return;
      if (index >= paragraphs.length) {
        setSpeaking(false);
        return;
      }
      Speech.speak(paragraphs[index], {
        language: selectedLanguage === 'te' ? 'te-IN' : 'en-US',
        onDone: () => speakParagraph(index + 1),
        onStopped: () => {
          if (token === speechRun.current) setSpeaking(false);
        },
        onError: () => {
          if (token === speechRun.current) setSpeaking(false);
        },
      });
    };
    speakParagraph(0);
  };

  const stop = () => {
    speechRun.current += 1;
    void Speech.stop().then(() => setSpeaking(false));
  };

  if (!bundle.review.verified) {
    return <PlanHeld bundle={bundle} />;
  }

  return (
    <PatientScreen
      title={telugu ? 'వినండి' : 'Listen'}
      subtitle={telugu ? 'మీ ప్రణాళికను శబ్దంగా వినండి' : 'Listen to your care plan'}
    >
      <View style={styles.status}>
        <View style={[styles.dot, speaking && styles.dotLive]} />
        <Text style={[styles.statusText, telugu && styles.statusTextTe]}>
          {speaking
            ? telugu ? 'ఇప్పుడు చదువుతోంది' : 'Reading now'
            : telugu ? 'సిద్ధంగా ఉంది' : 'Ready'}
        </Text>
        <Text style={[styles.languageNow, telugu && styles.statusTextTe]}>{telugu ? 'తెలుగు' : 'English'}</Text>
      </View>

      <View style={styles.controls}>
        <PrimaryButton
          label={telugu ? 'చదివి వినిపించండి' : 'Read aloud'}
          onPress={speak}
          disabled={!paragraphs.length || speaking}
        />
        <PrimaryButton
          label={telugu ? 'ఆపండి' : 'Stop'}
          onPress={stop}
          disabled={!speaking}
          tone="quiet"
        />
      </View>

      <Card>
        <SectionTitle script={telugu ? 'te' : undefined}>{telugu ? 'మీ ప్రణాళిక' : 'Your plan'}</SectionTitle>
        {paragraphs.length ? (
          <Text selectable style={telugu ? textStyles.bodyTe : textStyles.body}>
            {localizedPlan}
          </Text>
        ) : (
          <Text style={textStyles.bodyTe}>
            ఈ బండిల్‌లో తెలుగు ప్రణాళిక లేదు. Englishలో చూపించడానికి English ఎంచుకోండి.
          </Text>
        )}
      </Card>
      <Text style={telugu ? styles.noteTe : textStyles.muted}>
        {telugu
          ? 'మీ పరికరంలోని స్వర సదుపాయం ఉపయోగించబడుతుంది.'
          : 'Uses the voice available on your device.'}
      </Text>
    </PatientScreen>
  );
}

const styles = StyleSheet.create({
  status: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.x2,
    alignSelf: 'flex-start',
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.accentLine,
  },
  dot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: colors.ruleStrong,
  },
  dotLive: {
    backgroundColor: colors.accent,
  },
  statusText: {
    color: colors.ink,
    fontFamily: fonts.sans,
    fontSize: 14,
    fontWeight: '600',
  },
  statusTextTe: {
    fontFamily: fonts.telugu,
    fontWeight: '600',
    lineHeight: 22,
  },
  noteTe: {
    color: colors.muted,
    fontFamily: fonts.telugu,
    fontSize: 14,
    lineHeight: 24,
  },
  languageNow: {
    color: colors.accent,
    fontFamily: fonts.sans,
    fontSize: 14,
    fontWeight: '600',
  },
  controls: {
    gap: space.x2,
  },
});
