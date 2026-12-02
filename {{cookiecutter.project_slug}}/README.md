# {{cookiecutter.project_slug}}

## Table of Contents

1. [Project Description](#project-description)
2. [Project Structure](#project-structure)
3. [Install Dependencies](#install-dependencies)
4. [Getting Started](#getting-started)
   - [Android](#android)
   - [iOS](#ios)
   - [Web](#web)
   
## Project Description

{{cookiecutter.project_description}}

## Runtime Requirements

- React Native `0.87.1`
- Node.js `^22.13.0 || ^24.3.0 || >=26.0.0`
- JDK 17, Android SDK Platform 37, and Android SDK Build-Tools 37.0.0
- Xcode and CocoaPods for iOS builds (minimum deployment target: iOS 15.1)

## Install Dependencies

Install dependencies with Yarn before starting Metro:

```sh
yarn install
```

The included Yarn configuration uses `node_modules`, which the native tooling requires.
The existing Create React App web toolchain declares a TypeScript 3–4 peer dependency,
while this React Native baseline uses TypeScript 6. Yarn reports this mismatch as a
warning; npm's default dependency installation rejects it. The web toolchain remains
on Create React App 5 until it is migrated separately.

## Project Structure

    .
    ├── ...
    ├── android                 
    ├── ios                     
    ├── public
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

### iOS

For iOS, remember to install CocoaPods dependencies (this only needs to be run on first clone or after updating native deps).

The first time you create a new project, run the Ruby bundler to install CocoaPods itself:

```sh
bundle install
```

Then, and every time you update your native dependencies, run:

```sh
bundle exec pod install
```

For more information, please visit [CocoaPods Getting Started guide](https://guides.cocoapods.org/using/getting-started.html).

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

# Learn More

### Web

You can build and deploy your React Native app in the web too!

To get started run:

```sh
yarn web:start
```

This will start a local development server so that you can iterate and preview your changes. Visit it at [localhost:3000](http://localhost:3000) (or set `PORT` to override the port).

To build the web version of the project you can run:

```sh
yarn run web:build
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
