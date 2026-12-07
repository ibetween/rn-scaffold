module.exports = {
  preset: '@react-native/jest-preset',
  transformIgnorePatterns: [
    'node_modules/(?!(jest-)?@?react-native|@react-native-community|@react-navigation|@react-native-vector-icons|react-redux|immer)',
  ],
  setupFiles: ['./jestSetup.js'],
  transform: {
    '^.+\\.(js|ts|tsx)$': '<rootDir>/scripts/jestGlobTransformer.js',
    '\\.(jpg|jpeg|png|gif|eot|otf|webp|svg|ttf|woff|woff2|mp4|webm|wav|mp3|m4a|aac|oga)$':
      '<rootDir>/fileTransformer.js',
  },
  moduleNameMapper: {
    '@options': '<rootDir>/src/options',
  },
};
