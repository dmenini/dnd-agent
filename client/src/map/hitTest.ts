import type { Cell } from '../protocol/protocol';
import {
  BOARD_PADDING,
  boardPixelSize,
  centerOffset,
  fitScale
} from './fitScale';
import { CELL_SIZE } from './theme';

export interface BoardTransform {
  scale: number;
  offsetX: number;
  offsetY: number;
}

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Scale and offset that place the board frame centered in its container. */
export function boardTransform(
  containerWidth: number,
  containerHeight: number,
  columns: number,
  rows: number
): BoardTransform {
  const size = boardPixelSize(columns, rows);
  const scale = fitScale(
    containerWidth,
    containerHeight,
    size.width,
    size.height
  );
  return {
    scale,
    offsetX: centerOffset(containerWidth, size.width, scale),
    offsetY: centerOffset(containerHeight, size.height, scale)
  };
}

function toBoardUnits(
  coordinate: number,
  offset: number,
  scale: number
): number {
  return (coordinate - offset) / scale - BOARD_PADDING;
}

/** The cell under a point in container pixels, or null over the frame padding or outside the grid. */
export function cellAtPoint(
  point: { x: number; y: number },
  transform: BoardTransform,
  columns: number,
  rows: number
): Cell | null {
  const boardX = toBoardUnits(point.x, transform.offsetX, transform.scale);
  const boardY = toBoardUnits(point.y, transform.offsetY, transform.scale);
  if (boardX < 0 || boardY < 0) {
    return null;
  }
  const x = Math.floor(boardX / CELL_SIZE);
  const y = Math.floor(boardY / CELL_SIZE);
  return x < columns && y < rows ? [x, y] : null;
}

/** The pixel rectangle of a cell inside the container. */
export function cellRect(cell: Cell, transform: BoardTransform): Rect {
  const side = CELL_SIZE * transform.scale;
  return {
    x:
      transform.offsetX +
      (BOARD_PADDING + cell[0] * CELL_SIZE) * transform.scale,
    y:
      transform.offsetY +
      (BOARD_PADDING + cell[1] * CELL_SIZE) * transform.scale,
    width: side,
    height: side
  };
}
