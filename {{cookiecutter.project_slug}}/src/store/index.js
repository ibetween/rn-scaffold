import storeSlices from './*/*.slice.js';

const REQUIRED_SLICE_PROPS = [
  'actions',
  'caseReducers',
  'name',
  'reducer',
  'getInitialState',
];

export const isValidSlice = slice =>
  REQUIRED_SLICE_PROPS.every(prop => prop in slice);

export const slices = storeSlices
  .filter(slice => slice.value.slice && isValidSlice(slice.value.slice))
  .map(slice => slice.value.slice);

export const connectors = slices.reduce((acc, slice) => {
  let name = slice.name.charAt(0).toUpperCase() + slice.name.slice(1);
  acc[name] = slice.reducer;
  return acc;
}, {});
