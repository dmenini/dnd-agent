import { expect, it } from 'vitest';
import {
  boardTransform,
  cellAtPoint,
  cellRect
} from '../../../src/map/hitTest';
import { BOARD_PADDING } from '../../../src/map/fitScale';
import { CELL_SIZE } from '../../../src/map/theme';

const COLUMNS = 4;
const ROWS = 3;
const WIDE = { width: 800, height: 600 };
const SMALL = { width: 400, height: 300 };

function center(rect: { x: number; y: number; width: number; height: number }) {
  return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
}

it.each([WIDE, SMALL])(
  'cellAtPoint inverts the scale and offset for a %o container',
  (container) => {
    const transform = boardTransform(
      container.width,
      container.height,
      COLUMNS,
      ROWS
    );
    for (let y = 0; y < ROWS; y += 1) {
      for (let x = 0; x < COLUMNS; x += 1) {
        const point = center(cellRect([x, y], transform));
        expect(cellAtPoint(point, transform, COLUMNS, ROWS)).toEqual([x, y]);
      }
    }
  }
);

it('cellAtPoint is null over the frame padding and outside the grid', () => {
  const transform = boardTransform(WIDE.width, WIDE.height, COLUMNS, ROWS);
  const origin = cellRect([0, 0], transform);
  const last = cellRect([COLUMNS - 1, ROWS - 1], transform);
  const points = [
    { x: origin.x - (BOARD_PADDING * transform.scale) / 2, y: origin.y + 5 },
    { x: origin.x + 5, y: origin.y - (BOARD_PADDING * transform.scale) / 2 },
    { x: last.x + last.width + 3, y: last.y + 5 },
    { x: last.x + 5, y: last.y + last.height + 3 },
    { x: -10, y: -10 },
    { x: WIDE.width + 50, y: 10 }
  ];
  for (const point of points) {
    expect(cellAtPoint(point, transform, COLUMNS, ROWS)).toBeNull();
  }
});

it('cellRect width is the cell size times the scale', () => {
  const transform = boardTransform(SMALL.width, SMALL.height, COLUMNS, ROWS);
  const rect = cellRect([1, 1], transform);
  expect(rect.width).toBeCloseTo(CELL_SIZE * transform.scale);
  expect(rect.height).toBeCloseTo(CELL_SIZE * transform.scale);
});
