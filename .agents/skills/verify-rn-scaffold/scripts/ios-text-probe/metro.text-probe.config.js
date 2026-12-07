const {mergeConfig} = require('@react-native/metro-config');
const appConfig = require('./metro.config');

module.exports = mergeConfig(appConfig, {
  server: {
    rewriteRequestUrl: url =>
      url.replace(/\/index\.(bundle|map)(?=[?&/]|$)/, '/ios-text-probe.$1'),
  },
});
