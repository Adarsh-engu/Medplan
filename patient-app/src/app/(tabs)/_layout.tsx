import { Redirect, Tabs, router } from 'expo-router';
import { Platform, Pressable, StyleSheet, Text } from 'react-native';

import { colors } from '@/components/PatientScreen';
import { useCurrentPatientLanguage } from '@/hooks/useCurrentPatientBundle';
import { useSession } from '@/state/SessionContext';
import { fonts, label } from '@/theme';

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
        headerStyle: {
          backgroundColor: colors.paper,
          borderBottomColor: colors.rule,
          borderBottomWidth: 1,
        },
        headerTitleStyle: {
          color: colors.ink,
          fontFamily: fonts.serif,
          fontSize: 17,
          fontWeight: Platform.OS === 'android' ? '700' : '600',
        },
        headerShadowVisible: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.muted,
        tabBarStyle: {
          backgroundColor: colors.surface,
          borderTopColor: colors.rule,
          borderTopWidth: 1,
          height: 52,
          paddingTop: 8,
          paddingBottom: 8,
        },
        tabBarIconStyle: { display: 'none' },
        tabBarLabelPosition: 'beside-icon',
        tabBarLabelStyle: {
          fontFamily: fonts.sans,
          fontSize: 12,
          fontWeight: '600',
          letterSpacing: 0.2,
          marginBottom: 8,
        },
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
    paddingHorizontal: 16,
    paddingVertical: 8,
  },
  accountText: {
    ...label,
    color: colors.accent,
  },
});
