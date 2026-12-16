import { Platform } from 'react-native';

/**
 * One ink, one accent, three semantic states. The same system as the web page,
 * so a clinician moving between the two is reading the same instrument.
 */
export const colors = {
  paper: '#FAF8F3',
  surface: '#FFFFFF',
  ink: '#16211E',
  inkSoft: '#3E4A46',
  muted: '#5F6B66',
  rule: '#DBD5C8',
  ruleStrong: '#B0A896',
  accent: '#0F5C4A',
  accentSoft: '#E8F0EB',
  accentLine: '#B9D2C7',
  hold: '#8C2F1D',
  holdSoft: '#F8EAE4',
  holdLine: '#E0BFB3',
  pending: '#6F4A0B',
  pendingSoft: '#F7EFDE',
  pendingLine: '#E2CFA8',
  onAccent: '#FFFFFF',
};

/** Georgia on iOS and web, Noto Serif on Android: the document voice. */
export const fonts = {
  serif: Platform.select({ ios: 'Georgia', android: 'serif', default: 'Georgia' }),
  sans: Platform.select({ ios: 'System', android: 'sans-serif', default: 'system-ui' }),
  mono: Platform.select({ ios: 'Menlo', android: 'monospace', default: 'ui-monospace' }),
};

export const sizes = {
  micro: 11,
  small: 13,
  body: 15,
  reading: 16,
  title: 20,
  headline: 26,
  display: 30,
};

export const space = {
  x1: 4,
  x2: 8,
  x3: 12,
  x4: 16,
  x5: 20,
  x6: 28,
  x7: 36,
};

/** Uppercase tracking label, the only place we shout. */
export const label = {
  fontFamily: fonts.sans,
  fontSize: sizes.micro,
  fontWeight: '600' as const,
  letterSpacing: 1.2,
  textTransform: 'uppercase' as const,
  color: colors.muted,
};
