import { expect, it } from 'vitest';
import { startParamsFrom } from '../../../src/screen/startParams';

it.each([
  ['?encounter=briar_hollow&seed=3', { encounter: 'briar_hollow', seed: 3 }],
  ['?seed=7', { encounter: undefined, seed: 7 }],
  ['?encounter=wolf_pack', { encounter: 'wolf_pack', seed: undefined }],
  ['', { encounter: undefined, seed: undefined }],
  ['?encounter=&seed=', { encounter: undefined, seed: undefined }],
  ['?seed=abc', { encounter: undefined, seed: undefined }],
  ['?seed=-2', { encounter: undefined, seed: undefined }],
  ['?seed=1.5', { encounter: undefined, seed: undefined }],
  ['?seed=99999999999999999999', { encounter: undefined, seed: undefined }]
])('startParamsFrom_reads_%s', (search, expected) => {
  expect(startParamsFrom(search)).toEqual(expected);
});
