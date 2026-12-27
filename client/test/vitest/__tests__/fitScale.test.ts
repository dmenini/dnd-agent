import { expect, it } from 'vitest';
import {
  boardPixelSize,
  centerOffset,
  fitScale
} from '../../../src/map/fitScale';

it.each([
  [924, 528, 924, 528, 1],
  [462, 1000, 924, 528, 0.5],
  [1000, 264, 924, 528, 0.5]
])(
  'fitScale_fits_container_%ix%i_to_content_%ix%i',
  (width, height, contentWidth, contentHeight, expected) => {
    expect(fitScale(width, height, contentWidth, contentHeight)).toBeCloseTo(
      expected
    );
  }
);

it.each([
  [0, 500, 924, 528],
  [500, 0, 924, 528],
  [-5, 500, 924, 528],
  [500, 500, 0, 528]
])('fitScale_returns_one_for_unusable_size_%i_%i_%i_%i', (...sizes) => {
  expect(fitScale(...sizes)).toBe(1);
});

it('boardPixelSize_adds_the_frame_padding_to_the_grid', () => {
  expect(boardPixelSize(14, 8)).toEqual({ width: 948, height: 552 });
});

it.each([
  [1000, 500, 1, 250],
  [1000, 500, 2, 0],
  [1000, 1200, 1, 0]
])(
  'centerOffset_centers_content_%i_scaled_%f',
  (container, content, scale, expected) => {
    expect(centerOffset(container, content, scale)).toBe(expected);
  }
);
