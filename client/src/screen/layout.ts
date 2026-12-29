import { BREAKPOINTS } from '../map/theme';

/** `wide` is the desktop layout, `compact` narrows the panels, `stacked` puts the side panel under the map. */
export type LayoutMode = 'wide' | 'compact' | 'stacked';

export function layoutModeFor(width: number): LayoutMode {
  if (width <= BREAKPOINTS.stacked!) {
    return 'stacked';
  }
  return width <= BREAKPOINTS.compact! ? 'compact' : 'wide';
}
