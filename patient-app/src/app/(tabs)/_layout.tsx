import { Redirect, Tabs, router } from 'expo-router';
import { Pressable, StyleSheet, Text } from 'react-native';

import { colors } from '@/components/PatientScreen';
import { useCurrentPatientLanguage } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';

export default function TabLayout() {
  const { currentUser, signOut } = useSession();
  const language = useCurrentPatientLanguage();
  if (!currentUser) {
    return <Redirect href="/login" />;
  }

  const logOut = () => {
    signOut();
    router.replace('/login');
  };

  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: colors.background },
        headerTitleStyle: { color: colors.ink, fontWeight: '700' },
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.muted,
        tabBarStyle: { backgroundColor: colors.surface },
        headerRight: () => (
          <Pressable accessibilityRole="button" onPress={logOut} style={styles.accountButton}>
            <Text style={styles.accountText}>Switch account</Text>
          </Pressable>
        ),
      }}
    >
      <Tabs.Screen
        name="plan"
        options={{
          title: language === 'te' ? 'ప్రణాళిక' : 'Plan',
          tabBarLabel: language === 'te' ? 'ప్రణాళిక' : 'Plan',
        }}
      />
      <Tabs.Screen
        name="timetable"
        options={{
          title: language === 'te' ? 'మందుల సమయాలు' : 'Timetable',
          tabBarLabel: language === 'te' ? 'సమయాలు' : 'Timetable',
        }}
      />
      <Tabs.Screen
        name="fridge-sheet"
        options={{
          title: language === 'te' ? 'ఫ్రిజ్ షీట్' : 'Fridge sheet',
          tabBarLabel: language === 'te' ? 'ఫ్రిజ్' : 'Fridge',
        }}
      />
      <Tabs.Screen
        name="voice"
        options={{
          title: language === 'te' ? 'వాయిస్' : 'Voice',
          tabBarLabel: language === 'te' ? 'వాయిస్' : 'Voice',
        }}
      />
    </Tabs>
  );
}

const styles = StyleSheet.create({
  accountButton: {
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  accountText: {
    color: colors.accent,
    fontSize: 13,
    fontWeight: '600',
  },
});
