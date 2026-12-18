import {
  addNotificationResponseReceivedListener,
  getLastNotificationResponseAsync,
  type NotificationResponse,
} from 'expo-notifications';
import { Stack, useRouter } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { Platform } from 'react-native';

import { configureMedplanNotificationHandler } from '@/notificationService';
import { SessionProvider, useSession } from '@/state/SessionContext';

configureMedplanNotificationHandler();

function NotificationResponseBridge() {
  const router = useRouter();
  const { currentPatientId } = useSession();

  useEffect(() => {
    if (Platform.OS === 'web') return;

    const handleResponse = (response: NotificationResponse | null) => {
      const data = response?.notification.request.content.data as
        | { url?: unknown; patientId?: unknown }
        | undefined;
      if (data?.url === '/(tabs)/timetable' && currentPatientId && data.patientId === currentPatientId) {
        router.push('/(tabs)/timetable');
      }
    };

    void getLastNotificationResponseAsync()
      .then(handleResponse)
      .catch(() => undefined);

    const subscription = addNotificationResponseReceivedListener((response) => {
      handleResponse(response);
    });
    return () => {
      subscription.remove();
    };
  }, [currentPatientId, router]);

  return null;
}

export default function RootLayout() {
  return (
    <SessionProvider>
      <NotificationResponseBridge />
      <StatusBar style="dark" />
      <Stack screenOptions={{ headerShown: false }} />
    </SessionProvider>
  );
}
