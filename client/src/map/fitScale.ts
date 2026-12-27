import { CELL_SIZE } from './theme';

export const BOARD_PADDING = 12;

/** Pixel size of the board frame around a grid of cells. */
export function boardPixelSize(
  columns: number,
  rows: number
): { width: number; height: number } {
  return {
    width: columns * CELL_SIZE + BOARD_PADDING * 2,
    height: rows * CELL_SIZE + BOARD_PADDING * 2
  };
}

/** Scale that fits the content into the container; 1 when a size is unusable. */
export function fitScale(
  containerWidth: number,
  containerHeight: number,
  contentWidth: number,
  contentHeight: number
): number {
  if (
    containerWidth <= 0 ||
    containerHeight <= 0 ||
    contentWidth <= 0 ||
    contentHeight <= 0
  ) {
    return 1;
  }
  return Math.min(
    containerWidth / contentWidth,
    containerHeight / contentHeight
  );
}

/** Offset that centers scaled content in the container; never negative. */
export function centerOffset(
  containerSize: number,
  contentSize: number,
  scale: number
): number {
  return Math.max(0, (containerSize - contentSize * scale) / 2);
}
