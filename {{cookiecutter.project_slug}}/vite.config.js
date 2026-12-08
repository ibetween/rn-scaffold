const path = require('path');
const {defineConfig, transformWithOxc} = require('vite');
const react = require('@vitejs/plugin-react');

const appDirectory = path.resolve(__dirname);
const srcDirectory = path.resolve(appDirectory, 'src');

const globImportPattern =
  /^import\s+([A-Za-z_$][\w$]*)\s+from\s+['"]([^'"]*\*[^'"]*)['"];?$/gm;

function importGlobMetaPlugin() {
  return {
    name: 'import-glob-meta',
    enforce: 'pre',
    transform(code, id) {
      if (!id.startsWith(srcDirectory)) {
        return null;
      }
      if (!globImportPattern.test(code)) {
        return null;
      }
      globImportPattern.lastIndex = 0;
      const transformed = code.replace(
        globImportPattern,
        (_, identifier, pattern) => {
          const tempVar = `__glob_${identifier}`;
          return [
            `const ${tempVar} = import.meta.glob(${JSON.stringify(pattern)}, {eager: true});`,
            `const ${identifier} = Object.entries(${tempVar}).map(([filePath, mod]) => {`,
            "  const segments = filePath.split('/');",
            "  const folder = segments.length > 2 ? segments[segments.length - 2] : '';",
            '  const value = mod && mod.default !== undefined ? mod.default : mod;',
            "  return {name: folder, package: `@modules/${folder}`, value};",
            '});',
          ].join('\n');
        },
      );
      return {code: transformed, map: null};
    },
  };
}

function jsxInJsPlugin() {
  return {
    name: 'jsx-in-js',
    enforce: 'pre',
    async transform(code, id) {
      const cleanId = id.split('?')[0];
      if (!cleanId.startsWith(srcDirectory) || !cleanId.endsWith('.js')) {
        return null;
      }
      return transformWithOxc(code, cleanId, {
        lang: 'jsx',
        jsx: {runtime: 'automatic'},
      });
    },
  };
}

const reactNativeWebPackage = 'react-native-web';

const webExtensions = [
  '.web.tsx',
  '.web.ts',
  '.web.jsx',
  '.web.js',
  '.tsx',
  '.ts',
  '.jsx',
  '.js',
  '.json',
];

module.exports = defineConfig(({mode}) => ({
  plugins: [
    importGlobMetaPlugin(),
    jsxInJsPlugin(),
    react({
      include: /\.[jt]sx?$/,
    }),
  ],
  define: {
    __DEV__: JSON.stringify(mode !== 'production'),
    'process.env.NODE_ENV': JSON.stringify(
      mode === 'production' ? 'production' : 'development',
    ),
  },
  resolve: {
    extensions: webExtensions,
    alias: [
      {
        find: /^react-native$/,
        replacement: reactNativeWebPackage,
      },
      {
        find: /^react-native-reanimated\/src\/(.*)/,
        replacement: 'react-native-reanimated/lib/module/$1',
      },
      {
        find: '@modules',
        replacement: path.resolve(appDirectory, 'src/modules'),
      },
      {
        find: '@screens',
        replacement: path.resolve(appDirectory, 'src/screens'),
      },
      {
        find: '@options',
        replacement: path.resolve(appDirectory, 'src/options'),
      },
      {
        find: '@store',
        replacement: path.resolve(appDirectory, 'src/store'),
      },
    ],
  },
  optimizeDeps: {
    include: [reactNativeWebPackage],
    exclude: ['react-native'],
    rolldownOptions: {
      plugins: [importGlobMetaPlugin()],
      resolve: {
        extensions: webExtensions,
        alias: {
          'react-native': reactNativeWebPackage,
        },
      },
      moduleTypes: {
        '.js': 'jsx',
      },
    },
  },
  build: {
    outDir: 'dist',
  },
}));
