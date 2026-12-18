import { StyleSheet, View } from 'react-native';

type TabName = 'plan' | 'time' | 'fridge' | 'voice';

export function TabMark({ name, color }: { name: TabName; color: string }) {
  if (name === 'plan') {
    return (
      <View style={[styles.sheet, { borderColor: color }]}>
        <View style={[styles.line, { backgroundColor: color }]} />
        <View style={[styles.line, styles.lineShort, { backgroundColor: color }]} />
      </View>
    );
  }
  if (name === 'time') {
    return (
      <View style={[styles.clock, { borderColor: color }]}>
        <View style={[styles.hand, { backgroundColor: color }]} />
      </View>
    );
  }
  if (name === 'fridge') {
    return (
      <View style={[styles.fridge, { borderColor: color }]}>
        <View style={[styles.fridgeBar, { backgroundColor: color }]} />
      </View>
    );
  }
  return (
    <View style={styles.voice}>
      <View style={[styles.bar, styles.barShort, { backgroundColor: color }]} />
      <View style={[styles.bar, { backgroundColor: color }]} />
      <View style={[styles.bar, styles.barMid, { backgroundColor: color }]} />
    </View>
  );
}

const styles = StyleSheet.create({
  sheet: {
    width: 16,
    height: 18,
    borderWidth: 1.5,
    borderRadius: 3,
    justifyContent: 'center',
    gap: 3,
    paddingHorizontal: 3,
  },
  line: {
    height: 1.5,
    borderRadius: 1,
  },
  lineShort: {
    width: '70%',
  },
  clock: {
    width: 18,
    height: 18,
    borderWidth: 1.5,
    borderRadius: 9,
    alignItems: 'center',
  },
  hand: {
    width: 1.5,
    height: 6,
    marginTop: 3,
    borderRadius: 1,
  },
  fridge: {
    width: 16,
    height: 18,
    borderWidth: 1.5,
    borderRadius: 3,
    overflow: 'hidden',
  },
  fridgeBar: {
    height: 4,
  },
  voice: {
    width: 18,
    height: 18,
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'center',
    gap: 2,
  },
  bar: {
    width: 3,
    height: 14,
    borderRadius: 2,
  },
  barShort: {
    height: 8,
  },
  barMid: {
    height: 11,
  },
});
