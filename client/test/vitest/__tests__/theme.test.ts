import { expect, it } from 'vitest';
import { colorOf, parseTokenColors } from '../../../src/map/theme';

it('parseTokenColors_reads_hex_to_number', () => {
  expect(parseTokenColors('--color-bronze: #c9a06a;')).toEqual({
    bronze: 0xc9a06a
  });
});

it('parseTokenColors_ignores_non_color_variables', () => {
  expect(parseTokenColors("--font-body: 'x';\n--cell-size: 66px;")).toEqual({});
});

it('colorOf_reads_the_mist_tone', () => {
  expect(colorOf('mist')).toBe(0xa99cc8);
});

it('colorOf_throws_on_unknown_token', () => {
  expect(() => colorOf('no-such-token')).toThrow('no-such-token');
});
