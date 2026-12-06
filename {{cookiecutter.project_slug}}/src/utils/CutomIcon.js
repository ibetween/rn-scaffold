import React from 'react';
import {View} from 'react-native';
import createIconSetFromIcoMoon from '@react-native-vector-icons/icomoon';

import icoMoonConfig from './selection.json';

const Icon = createIconSetFromIcoMoon(icoMoonConfig);

const CustomIcon = ({name, color = '#000', size = 27}) => (
  <View>
    <Icon name={name} size={size} color={color} />
  </View>
);

export default CustomIcon;
