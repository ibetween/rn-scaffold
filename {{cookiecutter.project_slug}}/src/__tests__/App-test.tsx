/**
 * @format
 */

import {Text} from 'react-native';
import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import App from '../../App';

// Note: import explicitly to use the types shipped with jest.
import {expect, jest, test} from '@jest/globals';

test('renders the initial screen', async () => {
  jest.useFakeTimers();
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;

  try {
    await ReactTestRenderer.act(() => {
      renderer = ReactTestRenderer.create(<App />);
    });

    expect(
      renderer!.root
        .findAllByType(Text)
        .some(node => node.props.children === 'Welcome to your brand new app!'),
    ).toBe(true);
  } finally {
    await ReactTestRenderer.act(() => {
      renderer?.unmount();
    });
    jest.clearAllTimers();
    jest.useRealTimers();
  }
});
