# React Native Scaffold

Current template baseline: React Native `0.87.1`

## Included Features

- **Organized Project Structure**: A structured directory for more streamlined development.

- **[React Navigation](https://reactnavigation.org/docs/getting-started/)**: A basic configuration to commence the development of your application's navigation.

- **Redux Integration with [Redux Toolkit](https://redux-toolkit.js.org/introduction/getting-started)**: A basic configuration to commence the development of your application's state management.

- **Code Formatting**:
    - [ESLint](https://eslint.org/docs/latest/use/getting-started): Ensures consistent code quality.
    - [Prettier](https://prettier.io/docs/en/): Provides uniform code formatting.


- **Testing**: [Jest](https://jestjs.io/docs/getting-started) integration for comprehensive application testing.

- **React Native Web**: Transition to web development with an already configured setup.

---

## Project Folder Structure:
```
├── android/               
├── ios/                    
├── README.md
├── app.json
├── package.json
├── public/
│   └── index.html
├── src/
│   ├── App.js
│   ├── index.js
│   ├── __tests__/
│   ├── assets/
│   ├── modules/
│   ├── options/
│   ├── screens/
│   ├── store/
│   └── utils/
└── yarn.lock

```

---

## Getting Started

### Prerequisites

Ensure "Cookiecutter" is installed on your system. If not available, please install using [this link](https://cookiecutter.readthedocs.io/en/latest/installation.html).

### Initial Setup

1. **Initiating the Project**:
    - Open a terminal on your local system.
    - Navigate to the directory where you want to create your new React Native project.
    - Run the following command:
      ```bash
      cookiecutter gh:IBetween/rn-scaffold
      ```
    - Provide the necessary inputs, including your project name.

2. **Accessing Your Project**:
    - Once the setup completes, navigate to the project directory.
    - Refer to the instructions in `<project_name>/Readme` for further guidance.

### Overview

This scaffold provides a foundational structure for your React Native projects, aiming to enhance your development efficiency.

### Runtime Requirements

- Node.js `^22.13.0 || ^24.3.0 || >=26.0.0`
- JDK 17, Android SDK Platform 37, and Android SDK Build-Tools 37.0.0
- Xcode and CocoaPods for iOS builds (minimum deployment target: iOS 15.1)

### Verifying Template Changes

Run the repository verification harness from the repo root to generate a disposable app in `/tmp`, install dependencies with Yarn, run Jest/ESLint/TypeScript/autolinking checks, render React Native Web in headless Chrome, verify live Metro bundling, build and launch on an iOS Simulator, and build and launch on a headless Android AVD:

```sh
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py all --source . --include-dev-server
```

For a faster JS/web/config-only pass without native compilation or virtual devices:

```sh
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py all --source . --include-dev-server --features toolchain,web,metro,native
```

Proof artifacts (logs, UI snapshots, and Web/iOS/Android screenshots) are written to `/tmp/rn-scaffold-evidence/<run-id>/` and survive scratch cleanup. See [`.agents/skills/verify-rn-scaffold/SKILL.md`](.agents/skills/verify-rn-scaffold/SKILL.md) and [`.agents/skills/verify-rn-scaffold/features/README.md`](.agents/skills/verify-rn-scaffold/features/README.md) for per-feature recipes and host prerequisites.

## Additional Configurations 

### **Icomoon Integration 🌔**

#### **1. Using the `selection.json` with Icomoon App**:

- Visit the [Icomoon app](https://icomoon.io/app/).
- Select "Import Icons" at the top-right.
- Upload the `selection.json` file located in `src/utils/`.
- Add or modify icons as required.
- Click `Generate Font` to update the font pack.
- Download the updated font pack.

#### **2. Updating the Font**:

- Extract the downloaded font pack.
- Replace the `Icomoon.ttf` in `src/assets/fonts` with the new file.
- Update the `selection.json` file in `src/utils` with the new file.

#### **iOS Configuration**:
- Re-build the project to update the font.

#### **Android Configuration**:

1. **Place Font in Assets**:
    - Replace the `Icomoon.ttf` in `android/app/src/main/assets/fonts` with the new file. If the `fonts` directory does not exist, create it.

2. **Reference in Application**:
    - Ensure the font family in your code corresponds to the font file name, excluding its extension, specifically 'Icomoon'.

#### **Usage in React Native Components**:

With the `CustomIcon.js` utility:

To use custom icons in your components:

```javascript
import CustomIcon from './src/utils/CustomIcon.js';

<CustomIcon name="my-icon" size={30} color="#900" />
```
