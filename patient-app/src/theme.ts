import { Platform } from 'react-native';

/**
 * One ink, one accent, three semantic states. The same system as the web page,
 * so a clinician moving between the two is reading the same instrument.
 */
export const colors = {
  paper: '#F4F7F5',
  surface: '#FFFFFF',
  ink: '#14221D',
  inkSoft: '#3E4A46',
  muted: '#52635D',
  rule: '#E3EBE7',
  ruleStrong: '#DCE3E0',
  accent: '#0F5C45',
  accentDeep: '#0B4634',
  accentSoft: '#ECF6F2',
  accentLine: '#CBE5DA',
  hold: '#8C2F1D',
  holdSoft: '#F8EAE4',
  holdLine: '#E0BFB3',
  pending: '#6F4A0B',
  pendingSoft: '#F7EFDE',
  pendingLine: '#E2CFA8',
  onAccent: '#FFFFFF',
};

/**
 * The webpage sets Source Serif, IBM Plex Sans, and Noto Sans Telugu.
 * Native builds use the closest installed faces; web loads the same families.
 */
export const fonts = {
  serif: Platform.select({
    web: '"Source Serif 4", Georgia, serif',
    ios: 'Georgia',
    android: 'serif',
    default: 'Georgia',
  }),
  sans: Platform.select({
    web: '"IBM Plex Sans", "Segoe UI", sans-serif',
    ios: 'System',
    android: 'sans-serif',
    default: 'system-ui',
  }),
  mono: Platform.select({
    web: '"IBM Plex Mono", ui-monospace, monospace',
    ios: 'Menlo',
    android: 'monospace',
    default: 'ui-monospace',
  }),
  telugu: Platform.select({
    web: '"Noto Sans Telugu", "Nirmala UI", sans-serif',
    default: undefined,
  }),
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

export const radius = {
  sm: 12,
  md: 16,
  lg: 22,
  pill: 999,
};

/** Soft lift used on the webpage cards, kept light so text stays the focus. */
export const cardShadow = {
  shadowColor: '#0F5C45',
  shadowOpacity: 0.08,
  shadowRadius: 14,
  shadowOffset: { width: 0, height: 8 },
  elevation: 2,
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
