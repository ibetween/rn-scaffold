import React from 'react';
import {AppRegistry, StyleSheet, Text, View} from 'react-native';
import {name as appName} from './app.json';

function TextProbe() {
  return (
    <View style={styles.screen}>
      <View style={[styles.tile, styles.emptyTile]}>
        <Text style={styles.letter}>{''}</Text>
      </View>
      <View style={[styles.tile, styles.letterTile]}>
        <Text style={styles.letter}>I</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#ffffff',
  },
  tile: {
    width: 160,
    height: 160,
    margin: 16,
    alignItems: 'center',
    justifyContent: 'center',
  },
  emptyTile: {backgroundColor: '#00ffff'},
  letterTile: {backgroundColor: '#ff00ff'},
  letter: {color: '#ffffff', fontSize: 96, fontWeight: '700'},
});

AppRegistry.registerComponent(appName, () => TextProbe);
