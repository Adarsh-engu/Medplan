import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  AndroidImportance,
  AndroidNotificationVisibility,
  SchedulableTriggerInputTypes,
  cancelScheduledNotificationAsync,
  getAllScheduledNotificationsAsync,
  getPermissionsAsync,
  requestPermissionsAsync,
  scheduleNotificationAsync,
  setNotificationChannelAsync,
  setNotificationHandler,
  type NotificationPermissionsStatus,
  type NotificationTriggerInput,
} from 'expo-notifications';
import { Platform } from 'react-native';

import type { PatientLanguage } from './demoAccounts';
import {
  MEDPLAN_NOTIFICATION_CHANNEL_ID,
  MEDPLAN_NOTIFICATION_ID_PREFIX,
  buildLocalTriggerDate,
  cancelAllMedplanNotifications,
  reconcilePatientNotifications,
  type ActiveScheduleRecord,
  type NotificationScheduler,
  type NotificationStateStorage,
  type PermissionState,
  type PlannedNotificationTrigger,
  type ReconcileOutcome,
} from './notificationPlanner';
import type { PatientBundle } from './types/carePlan';

const ACTIVE_SCHEDULE_STORAGE_KEY = '@patient-app/notifications:active';

let handlerConfigured = false;
let operationQueue: Promise<unknown> = Promise.resolve();

export function configureMedplanNotificationHandler(): void {
  if (Platform.OS === 'web' || handlerConfigured) {
    return;
  }
  handlerConfigured = true;
  setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
}

function mapPermissionStatus(
  settings: NotificationPermissionsStatus,
): PermissionState {
  if (settings.granted) return 'granted';
  if (settings.canAskAgain === false) return 'denied';
  return settings.status === 'denied' ? 'denied' : 'undetermined';
}

const expoScheduler: NotificationScheduler = {
  isSupported: () => Platform.OS !== 'web',
  getPermissionStatus: async () => {
    const current = await getPermissionsAsync();
    return mapPermissionStatus(current);
  },
  requestPermission: async () => {
    const current = await getPermissionsAsync();
    if (current.granted) return 'granted';
    const asked = await requestPermissionsAsync({
      ios: { allowAlert: true, allowSound: true, allowBadge: false },
    });
    return asked.granted ? 'granted' : 'denied';
  },
  ensureAndroidChannel: async () => {
    if (Platform.OS !== 'android') return;
    await setNotificationChannelAsync(MEDPLAN_NOTIFICATION_CHANNEL_ID, {
      name: 'Medication reminders',
      importance: AndroidImportance.DEFAULT,
      lockscreenVisibility: AndroidNotificationVisibility.PRIVATE,
      sound: 'default',
      vibrationPattern: [0, 200, 120, 200],
      enableVibrate: true,
    });
  },
  schedule: async (trigger: PlannedNotificationTrigger) => {
    const nativeTrigger: NotificationTriggerInput =
      trigger.kind === 'date' && trigger.dateKey
        ? {
            type: SchedulableTriggerInputTypes.DATE,
            date: buildLocalTriggerDate(trigger.dateKey, trigger.hour, trigger.minute),
            ...(Platform.OS === 'android'
              ? { channelId: MEDPLAN_NOTIFICATION_CHANNEL_ID }
              : {}),
          }
        : {
            type: SchedulableTriggerInputTypes.DAILY,
            hour: trigger.hour,
            minute: trigger.minute,
            ...(Platform.OS === 'android'
              ? { channelId: MEDPLAN_NOTIFICATION_CHANNEL_ID }
              : {}),
          };

    return scheduleNotificationAsync({
      identifier: trigger.identifier,
      content: {
        title: trigger.title,
        body: trigger.body,
        sound: 'default',
        data: trigger.data,
      },
      trigger: nativeTrigger,
    });
  },
  cancelMany: async (identifiers: readonly string[]) => {
    await Promise.all(
      identifiers.map((identifier) =>
        cancelScheduledNotificationAsync(identifier).catch(() => undefined),
      ),
    );
  },
  getScheduledMedplanIds: async () => {
    const all = await getAllScheduledNotificationsAsync();
    return all
      .map((item) => item.identifier)
      .filter((identifier) => identifier.startsWith(MEDPLAN_NOTIFICATION_ID_PREFIX));
  },
};

const asyncStorageAdapter: NotificationStateStorage = {
  getActiveRecord: async () => {
    try {
      const raw = await AsyncStorage.getItem(ACTIVE_SCHEDULE_STORAGE_KEY);
      if (!raw) return null;
      const parsed: unknown = JSON.parse(raw);
      if (
        typeof parsed !== 'object' ||
        parsed === null ||
        typeof (parsed as ActiveScheduleRecord).patientId !== 'string' ||
        typeof (parsed as ActiveScheduleRecord).signature !== 'string' ||
        !Array.isArray((parsed as ActiveScheduleRecord).scheduledIds)
      ) {
        return null;
      }
      return parsed as ActiveScheduleRecord;
    } catch {
      return null;
    }
  },
  setActiveRecord: async (record: ActiveScheduleRecord | null) => {
    if (record === null) {
      await AsyncStorage.removeItem(ACTIVE_SCHEDULE_STORAGE_KEY);
    } else {
      await AsyncStorage.setItem(ACTIVE_SCHEDULE_STORAGE_KEY, JSON.stringify(record));
    }
  },
};

function enqueue<T>(work: () => Promise<T>): Promise<T> {
  const next = operationQueue.then(work, work);
  operationQueue = next.catch(() => undefined);
  return next;
}

export function syncPatientNotifications(params: {
  bundle: PatientBundle | undefined;
  language: PatientLanguage;
  optedIn: boolean;
  now?: Date;
  requestPermissionIfNeeded?: boolean;
}): Promise<ReconcileOutcome> {
  return enqueue(() =>
    reconcilePatientNotifications(expoScheduler, asyncStorageAdapter, {
      bundle: params.bundle,
      language: params.language,
      optedIn: params.optedIn,
      now: params.now ?? new Date(),
      requestPermissionIfNeeded: params.requestPermissionIfNeeded ?? false,
    }),
  );
}

export function cancelDeviceNotifications(): Promise<void> {
  return enqueue(() => cancelAllMedplanNotifications(expoScheduler, asyncStorageAdapter));
}
