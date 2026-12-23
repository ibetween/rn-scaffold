# {{cookiecutter.project_slug}}

## Table of Contents

1. [Project Description](#project-description)
2. [Project Structure](#project-structure)
3. [Install Dependencies](#install-dependencies)
4. [React Native text patch](#react-native-text-patch)
5. [Getting Started](#getting-started)
   - [Android](#android)
   - [iOS](#ios)
   - [Web](#web)
   
## Project Description

{{cookiecutter.project_description}}

## Runtime Requirements

- React Native `0.88.1`, with a patch to its iOS text measurement (see [React Native text patch](#react-native-text-patch))
- Node.js `^22.13.0 || ^24.3.0 || >=26.0.0`
- Yarn 2 or later
- JDK 17, Android SDK Platform 37, and Android SDK Build-Tools 37.0.0
- Xcode and CocoaPods for iOS builds (minimum deployment target: iOS 15.1)

## Install Dependencies

Install dependencies with Yarn 2 or later before starting Metro:

```sh
yarn install
```

The included `.yarnrc.yml` configures Yarn to use `node_modules`, which the native tooling requires.

`yarn install` also applies the React Native patch in `.yarn/patches/`. npm and Yarn 1 don't apply Yarn patches, so don't install dependencies with them. If `yarn --version` prints `1.x`, run `yarn set version stable` in the project first. After installing, the `npm run` commands below work as well as the `yarn` ones.

## React Native text patch

React Native 0.88.1 can draw a lone letter "I" as blank text on iOS. Its text measurer measures an empty string as the placeholder "I", sets that measurement's width to 0, and caches it under the placeholder. A real "I" in the same style and size then reuses the cached width of 0 and isn't drawn. React Native 0.89 moves the width change outside the cache. Android measures text differently and isn't affected.

Until the app moves to React Native 0.89 or later, it carries that change itself:

- `.yarn/patches/react-native-npm-0.88.1-a4d70138b4.patch` changes `ReactCommon/react/renderer/textlayoutmanager/platform/ios/react/renderer/textlayoutmanager/TextLayoutManager.mm`. The `react-native@0.88.1` entry in `resolutions` in `package.json` makes `yarn install` apply it.
- CocoaPods normally downloads a prebuilt React Native core, which doesn't include the patch. `ios/Podfile` sets `RCT_USE_PREBUILT_RNCORE` to `0`, so `pod install` compiles React Native from `node_modules/react-native` instead. A first iOS build takes about 5 minutes on an Apple M2 Mac, compared with about 2.5 minutes with the prebuilt core. Later builds are incremental.
- `ios/Podfile` checks the installed `TextLayoutManager.mm` and stops `pod install` with `is missing the text measurement fix` if dependencies were installed without the patch.

To change the patch, run `yarn patch react-native@npm:0.88.1`, edit the folder it prints, and run `yarn patch-commit -s <folder>`. Then run `pod install` in `ios/` and build again.

After upgrading to React Native 0.89 or later, remove the patch:

1. Delete `.yarn/patches/react-native-npm-0.88.1-a4d70138b4.patch` and the `react-native@0.88.1` entry in `resolutions`, then run `yarn install`.
2. In `ios/Podfile`, delete the `RCT_USE_PREBUILT_RNCORE` line and the comment above it, and the `require_text_measurement_fix` method and its call. Then run `pod install`. Builds go back to the prebuilt core.
3. Build the iOS app and check that a `<Text>I</Text>` placed after an empty `<Text>` with the same style still shows its letter.

## Project Structure

    .
    ├── ...
    ├── android                 
    ├── ios                     
    ├── public
    ├── scripts
    ├── src
        ├── modules
        ├── options
        ├── screens
        ├── store               
    ├── ...
    ├── README.md
    └── ...

# Getting Started

> **Note**: Make sure you have completed the [Set Up Your Environment](https://reactnative.dev/docs/set-up-your-environment) guide before proceeding.

## Step 1: Start Metro

First, you will need to run **Metro**, the JavaScript build tool for React Native.

To start the Metro dev server, run the following command from the root of your React Native project:

```sh
# Using npm
npm start

# OR using Yarn
yarn start
```

## Step 2: Build and run your app

With Metro running, open a new terminal window/pane from the root of your React Native project, and use one of the following commands to build and run your Android or iOS app:

### Android

```sh
# Using npm
npm run android

# OR using Yarn
yarn android
```

`android/app/src/main/java/com/{{cookiecutter.project_slug}}/MainActivity.kt` installs `RNScreensFragmentFactory()` on `supportFragmentManager` before `super.onCreate(savedInstanceState)` so reopening the app after Android kills a long-idle backgrounded process detaches restored `react-native-screens` fragments cleanly instead of crashing with `Screen fragments should never be restored`. Keep that `onCreate` override when editing `MainActivity.kt`; `scripts/androidConfig.test.js` checks it.

### iOS

For iOS, remember to install CocoaPods dependencies (this only needs to be run on first clone or after updating native deps).

The first time you create a new project, run the Ruby bundler to install CocoaPods itself:

```sh
bundle install
```

Then, and every time you update your native dependencies or the React Native patch, run:

```sh
bundle exec pod install
```

The first iOS build compiles React Native from source and takes about 5 minutes on an Apple M2 Mac (see [React Native text patch](#react-native-text-patch)).

For more information, please visit [CocoaPods Getting Started guide](https://guides.cocoapods.org/using/getting-started.html).

`pod install` also raises every pod resource-bundle target (such as a library's privacy-manifest bundle) to the React Native minimum iOS version. Without this, a library whose podspec declares an older target fails on current Xcode with `IPHONEOS_DEPLOYMENT_TARGET is set to 13.0, but the range of supported deployment target versions is 15.0 to …`. Keep the `raise_resource_bundle_deployment_targets(installer)` call in the `post_install` block of `ios/Podfile` when you edit it.

```sh
# Using npm
npm run ios

# OR using Yarn
yarn ios
```

If everything is set up correctly, you should see your new app running in the Android Emulator, iOS Simulator, or your connected device.

This is one way to run your app — you can also build it directly from Android Studio or Xcode.

## Step 3: Modify your app

Now that you have successfully run the app, let's make changes!

Open `App.tsx` in your text editor of choice and make some changes. When you save, your app will automatically update and reflect these changes — this is powered by [Fast Refresh](https://reactnative.dev/docs/fast-refresh).

When you want to forcefully reload, for example to reset the state of your app, you can perform a full reload:

- **Android**: Press the <kbd>R</kbd> key twice or select **"Reload"** from the **Dev Menu**, accessed via <kbd>Ctrl</kbd> + <kbd>M</kbd> (Windows/Linux) or <kbd>Cmd ⌘</kbd> + <kbd>M</kbd> (macOS).
- **iOS**: Press <kbd>R</kbd> in iOS Simulator.

## Congratulations! :tada:

### Now what?

- If you want to add this new React Native code to an existing application, check out the [Integration guide](https://reactnative.dev/docs/integration-with-existing-apps).
- If you're curious to learn more about React Native, check out the [docs](https://reactnative.dev/docs/getting-started).

# Troubleshooting

If you're having issues getting the above steps to work, see the [Troubleshooting](https://reactnative.dev/docs/troubleshooting) page.

- **`pod install` stops with `TextLayoutManager.mm is missing the text measurement fix`:** dependencies were installed with npm or Yarn 1, which skip the React Native patch. Delete `node_modules`, run `yarn install` with Yarn 2 or later, then run `pod install` again.
- **A lone "I" is still blank on iOS after changing the patch:** run `pod install` in `ios/`, then build again so Xcode recompiles React Native from the patched source.

# Learn More

### Web

You can build and deploy your React Native app in the web too (powered by Vite + React Native Web)!

To get started run:

```sh
yarn web:start
```

This will start a local Vite development server so that you can iterate and preview your changes. Visit it at [localhost:5173](http://localhost:5173) (or pass `--port <port>` to override the port).

Vite pre-bundles the packages your app imports when the server starts, following the glob imports that discover screens and modules. If the terminal shows `dependency optimized: <package>` or `optimized dependencies changed. reloading` after you open the page, Vite missed that package at startup and reloaded the page once it found it. That happens when a package is reached only through an alias such as `react-native` → `react-native-web`; add it to `optimizeDeps.include` in `vite.config.js`. Run `yarn web:start --force` to rebuild the dependency cache from scratch.

To build the production web bundle into `dist/`, run:

```sh
yarn web:build
```

### Testing

[Jest](https://jestjs.io/docs/getting-started) is integrated for comprehensive application testing.
- To run the tests, run the following command:
```sh
yarn test
```
or
```sh
npm run test
```

Screens, modules, and store slices are discovered through glob imports such as `import mods from './*/index.js'`. Jest transforms files through `scripts/jestGlobTransformer.js`, which adds the matched folders to Jest's cache key, so adding or renaming a folder under `src/screens/`, `src/modules/`, or `src/store/` is picked up on the next run without clearing Jest's cache.
