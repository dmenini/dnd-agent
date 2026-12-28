import type { Cell } from '../protocol/protocol';
import type { CellVerdict } from './reach';
import type { FoeTarget } from './targets';

/** Mirrors the server's limit on route waypoints (`MAX_WAYPOINTS` in `dnd/engine/choices.py`). */
export const MAX_WAYPOINTS = 10;

export interface InteractionState {
  hover: Cell | null;
  focus: Cell | null;
  waypoints: Cell[];
  selectedFoe: string | null;
}

export function emptyState(focus: Cell | null): InteractionState {
  return { hover: null, focus, waypoints: [], selectedFoe: null };
}

export function moveFocus(
  state: InteractionState,
  deltaX: number,
  deltaY: number,
  columns: number,
  rows: number
): InteractionState {
  const [x, y] = state.focus ?? [0, 0];
  const focus: Cell = [
    Math.min(columns - 1, Math.max(0, x + deltaX)),
    Math.min(rows - 1, Math.max(0, y + deltaY))
  ];
  return { ...state, focus };
}

/** Esc takes back one thing at a time: the waypoints first, then the selected foe. */
export function pressEscape(state: InteractionState): InteractionState {
  if (state.waypoints.length > 0) {
    return { ...state, waypoints: [] };
  }
  if (state.selectedFoe !== null) {
    return { ...state, selectedFoe: null };
  }
  return state;
}

export function pruneSelection(
  state: InteractionState,
  targets: FoeTarget[]
): InteractionState {
  if (
    state.selectedFoe === null ||
    targets.some((target) => target.id === state.selectedFoe)
  ) {
    return state;
  }
  return { ...state, selectedFoe: null };
}

/** The waypoints of a route to `to`. A last waypoint on `to` adds no leg, so it is dropped. */
export function routeVia(to: Cell, waypoints: Cell[]): Cell[] {
  const last = waypoints[waypoints.length - 1];
  return last !== undefined && last[0] === to[0] && last[1] === to[1]
    ? waypoints.slice(0, -1)
    : waypoints;
}

/** What the last route preview said about the cell under the pointer. */
export type PreviewStatus = 'none' | 'ok' | 'failed';

export type ClickOutcome =
  | { type: 'move'; to: Cell; via: Cell[] }
  | { type: 'waypoint'; cell: Cell }
  | { type: 'select'; foe: string }
  | { type: 'none' };

export interface ClickInput {
  cell: Cell;
  shift: boolean;
  verdict: CellVerdict;
  foeAtCell: FoeTarget | null;
  state: InteractionState;
  previewStatus: PreviewStatus;
  active: boolean;
}

/** A click never attacks: a foe is only selected. A square moves, or with Shift adds a waypoint the server has approved. */
export function resolveClick(input: ClickInput): ClickOutcome {
  const { cell, shift, verdict, foeAtCell, state, previewStatus } = input;
  if (!input.active) {
    return { type: 'none' };
  }
  if (foeAtCell !== null) {
    return { type: 'select', foe: foeAtCell.id };
  }
  if (verdict.kind !== 'reach') {
    return { type: 'none' };
  }
  if (!shift) {
    return previewStatus === 'failed'
      ? { type: 'none' }
      : { type: 'move', to: cell, via: routeVia(cell, state.waypoints) };
  }
  const last = state.waypoints[state.waypoints.length - 1];
  const repeated =
    last !== undefined && last[0] === cell[0] && last[1] === cell[1];
  return previewStatus === 'ok' &&
    state.waypoints.length < MAX_WAYPOINTS &&
    !repeated
    ? { type: 'waypoint', cell }
    : { type: 'none' };
}

export type AimClickOutcome =
  { type: 'pin'; cell: Cell } | { type: 'confirm' } | { type: 'none' };

/** A click on a legal cell pins the aim; a click on the pinned cell confirms it; an illegal cell does nothing. */
export function resolveAimClick(input: {
  cell: Cell;
  legal: boolean;
  pinned: Cell | null;
}): AimClickOutcome {
  const { cell, legal, pinned } = input;
  if (!legal) {
    return { type: 'none' };
  }
  if (pinned !== null && pinned[0] === cell[0] && pinned[1] === cell[1]) {
    return { type: 'confirm' };
  }
  return { type: 'pin', cell };
}
