import { expect, it } from 'vitest';
import {
  boardTransform,
  cellAtPoint,
  cellRect,
  popoverPlacement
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

const BOX = { width: 800, height: 600 };
const POPOVER = { width: 260, height: 120 };

it('popoverPlacement opens to the right of the cell when there is room', () => {
  const placement = popoverPlacement(
    { x: 100, y: 100, width: 66, height: 66 },
    BOX,
    POPOVER
  );
  expect(placement).toEqual({ left: 166 + 8, top: 100 });
});

it('popoverPlacement flips to the left near the right edge', () => {
  const placement = popoverPlacement(
    { x: 700, y: 100, width: 66, height: 66 },
    BOX,
    POPOVER
  );
  expect(placement.left).toBe(700 - 8 - POPOVER.width);
});

it('popoverPlacement clamps the top inside the box', () => {
  const placement = popoverPlacement(
    { x: 100, y: 580, width: 66, height: 66 },
    BOX,
    POPOVER
  );
  expect(placement.top).toBe(BOX.height - POPOVER.height);
  expect(
    popoverPlacement({ x: 100, y: -20, width: 66, height: 66 }, BOX, POPOVER)
      .top
  ).toBe(0);
});
