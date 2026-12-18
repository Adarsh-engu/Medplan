import { Redirect, Tabs } from 'expo-router';
import { StyleSheet } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { colors } from '@/components/PatientScreen';
import { TabMark } from '@/components/TabMark';
import { useCurrentPatientLanguage } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';
import { fonts } from '@/theme';

export default function TabLayout() {
  const { currentUser } = useSession();
  const language = useCurrentPatientLanguage();
  const insets = useSafeAreaInsets();
  if (!currentUser) {
    return <Redirect href="/login" />;
  }

  const telugu = language === 'te';

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.muted,
        tabBarStyle: {
          backgroundColor: colors.surface,
          borderTopColor: colors.rule,
          borderTopWidth: StyleSheet.hairlineWidth,
          height: 62 + insets.bottom,
          paddingTop: 8,
          paddingBottom: Math.max(insets.bottom, 8),
          elevation: 0,
          shadowOpacity: 0,
        },
        tabBarLabelStyle: {
          fontFamily: telugu ? fonts.telugu : fonts.sans,
          fontSize: telugu ? 11 : 11,
          fontWeight: '600',
          letterSpacing: 0,
          marginTop: 2,
        },
      }}
    >
      <Tabs.Screen name="index" options={{ href: null }} />
      <Tabs.Screen
        name="plan"
        options={{
          title: telugu ? 'ప్రణాళిక' : 'Plan',
          tabBarLabel: telugu ? 'ప్రణాళిక' : 'Plan',
          tabBarIcon: ({ color }) => <TabMark name="plan" color={color} />,
        }}
      />
      <Tabs.Screen
        name="timetable"
        options={{
          title: telugu ? 'సమయాలు' : 'Timetable',
          tabBarLabel: telugu ? 'సమయాలు' : 'Timetable',
          tabBarIcon: ({ color }) => <TabMark name="time" color={color} />,
        }}
      />
      <Tabs.Screen
        name="fridge-sheet"
        options={{
          title: telugu ? 'ఫ్రిజ్' : 'Fridge',
          tabBarLabel: telugu ? 'ఫ్రిజ్' : 'Fridge',
          tabBarIcon: ({ color }) => <TabMark name="fridge" color={color} />,
        }}
      />
      <Tabs.Screen
        name="voice"
        options={{
          title: telugu ? 'వాయిస్' : 'Voice',
          tabBarLabel: telugu ? 'వాయిస్' : 'Voice',
          tabBarIcon: ({ color }) => <TabMark name="voice" color={color} />,
        }}
      />
    </Tabs>
  );
}
