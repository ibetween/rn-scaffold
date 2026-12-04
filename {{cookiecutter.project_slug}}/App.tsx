import React, {useContext} from 'react';
import {Provider} from 'react-redux';
import 'react-native-gesture-handler';
import {NavigationContainer} from '@react-navigation/native';
import {createStackNavigator} from '@react-navigation/stack';
import type {ParamListBase} from '@react-navigation/native';
import type {StackScreenProps} from '@react-navigation/stack';
import {configureStore, createReducer, combineReducers} from '@reduxjs/toolkit';

import {screens} from '@screens';
import {modules, reducers, hooks, initialRoute} from '@modules';
import {connectors} from '@store';

const Stack = createStackNavigator();

import {GlobalOptionsContext, OptionsContext, getOptions} from '@options';

type ScreenProps = StackScreenProps<ParamListBase>;
type NavigationModule = {
  package: string;
  value: {
    title: string;
    navigator: React.ComponentType<ScreenProps>;
  };
};
type ModuleHook = {
  name: string;
  value: () => unknown;
};

const getNavigation = (
  moduleEntries: NavigationModule[],
  screenEntries: NavigationModule[],
  initialRouteName: string,
) => {
  const Navigation = () => {
    const routes = moduleEntries.concat(screenEntries).map(mod => {
      const pakage = mod.package;
      const name = mod.value.title;
      const Navigator = mod.value.navigator;
      // eslint-disable-next-line react/no-unstable-nested-components
      const Component = (props: ScreenProps) => {
        return (
          <OptionsContext.Provider value={getOptions(pakage)}>
            <Navigator {...props} />
          </OptionsContext.Provider>
        );
      };
      return <Stack.Screen key={name} name={name} component={Component} />;
    });

    const screenOptions = {headerShown: true};

    return (
      <NavigationContainer>
        <Stack.Navigator
          initialRouteName={initialRouteName}
          screenOptions={screenOptions}>
          {routes}
        </Stack.Navigator>
      </NavigationContainer>
    );
  };
  return Navigation;
};

const getStore = (globalState: Record<string, unknown>) => {
  const appReducer = createReducer(globalState, _ => {
    return globalState;
  });

  const reducer = combineReducers({
    app: appReducer,
    ...reducers,
    ...connectors,
  });

  return configureStore({
    reducer: reducer,
    middleware: getDefaultMiddleware => getDefaultMiddleware(),
  });
};

const App = () => {
  const global = useContext(GlobalOptionsContext);
  const Navigation = getNavigation(modules, screens, initialRoute);
  const store = getStore(global);

  let effects: Record<string, unknown> = {};
  hooks.map((hook: ModuleHook) => {
    effects[hook.name] = hook.value();
  });

  return (
    <Provider store={store}>
      <Navigation />
    </Provider>
  );
};

export default App;
