import {createSlice} from '@reduxjs/toolkit';
import {isValidSlice} from '../store';

test('accepts a slice created by Redux Toolkit', () => {
  const counter = createSlice({
    name: 'counter',
    initialState: 0,
    reducers: {increment: count => count + 1},
  });

  expect(isValidSlice(counter)).toBe(true);
});

test('rejects a plain object that only looks like a slice', () => {
  expect(isValidSlice({name: 'counter', reducer: state => state})).toBe(false);
});
