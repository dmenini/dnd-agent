import type { Cell, MovePreviewMessage, PartyView } from '../protocol/protocol';
import { heroTone, type Tone } from '../screen/creatures';
import type { InteractionState } from './interactionState';
import { cellVerdict, reachEdges, type Edge, type MoveContext } from './reach';
import type { FoeTarget } from './targets';

export type ReticleState = 'idle' | 'hover' | 'selected';

export interface OverlayRoute {
  path: Cell[];
  destination: Cell;
  provokes: { creatureCell: Cell; markerCell: Cell }[];
}

/** Everything the board draws on top of the map: reach, route, reticles and the focus square. */
export interface Overlay {
  tone: Tone;
  reachCells: Cell[];
  reachEdges: Edge[];
  route: OverlayRoute | null;
  waypoints: Cell[];
  hoverCell: Cell | null;
  reticles: { id: string; cell: Cell; state: ReticleState }[];
  /** Darts picked per foe while casting; the board draws a count badge on each. */
  darts: { id: string; count: number }[];
  focus: Cell | null;
}

export const emptyOverlay: Overlay = {
  tone: 'ember',
  reachCells: [],
  reachEdges: [],
  route: null,
  waypoints: [],
  hoverCell: null,
  reticles: [],
  darts: [],
  focus: null
};

function sameCell(first: Cell | null, second: Cell | null): boolean {
  return (
    first !== null &&
    second !== null &&
    first[0] === second[0] &&
    first[1] === second[1]
  );
}

function nextTo(first: Cell, second: Cell): boolean {
  return (
    Math.max(Math.abs(first[0] - second[0]), Math.abs(first[1] - second[1])) <=
    1
  );
}

/** Where to draw the provoke marker: the last step still next to the provoker. A drawing aid, not a rule. */
function buildRoute(
  view: PartyView,
  route: MovePreviewMessage
): OverlayRoute | null {
  const path = route.path as Cell[];
  const destination = path[path.length - 1];
  if (destination === undefined) {
    return null;
  }
  const start = view.creatures.find(
    (creature) => creature.id === view.active_actor
  )?.position;
  const steps: Cell[] = start === undefined ? path : [start, ...path];
  const provokes = route.provokes.flatMap((creatureId) => {
    const provoker = view.creatures.find(
      (creature) => creature.id === creatureId
    );
    if (provoker === undefined) {
      return [];
    }
    const adjacent = steps.filter((step) => nextTo(step, provoker.position));
    const markerCell = adjacent[adjacent.length - 1] ?? path[0]!;
    return [{ creatureCell: provoker.position, markerCell }];
  });
  return { path, destination, provokes };
}

export function buildOverlay(input: {
  view: PartyView;
  context: MoveContext | null;
  targets: FoeTarget[];
  state: InteractionState;
  route: MovePreviewMessage | null;
  boardFocused: boolean;
}): Overlay {
  const { view, context, targets, state, route, boardFocused } = input;
  const pointed = state.hover ?? (boardFocused ? state.focus : null);
  // Walls, allies and squares off the grid have nothing to show; a foe or a floor square does.
  const hoverCell =
    pointed !== null &&
    (targets.some((target) => sameCell(target.cell, pointed)) ||
      cellVerdict(pointed, context, view).kind !== 'none')
      ? pointed
      : null;
  return {
    tone:
      view.active_actor === null ? 'ember' : heroTone(view, view.active_actor),
    reachCells: context
      ? [...context.reachable.keys()].map(
          (key) => key.split(',').map(Number) as Cell
        )
      : [],
    reachEdges: context
      ? reachEdges(
          context,
          view.width,
          view.height,
          view.creatures.map((creature) => creature.position)
        )
      : [],
    route: route === null ? null : buildRoute(view, route),
    waypoints: state.waypoints,
    hoverCell,
    reticles: targets.map((target) => ({
      id: target.id,
      cell: target.cell,
      state:
        target.id === state.selectedFoe
          ? 'selected'
          : sameCell(hoverCell, target.cell)
            ? 'hover'
            : 'idle'
    })),
    darts: [],
    focus: boardFocused ? state.focus : null
  };
}

/** The overlay while an intent is open: reticles only on legal targets, with the darts picked on each. */
export function buildCastOverlay(input: {
  view: PartyView;
  targets: { id: string; cell: Cell; count: number }[];
  hover: Cell | null;
  focus: Cell | null;
}): Overlay {
  const { view, targets, hover, focus } = input;
  const hoveredTarget = targets.find((target) => sameCell(target.cell, hover));
  return {
    ...emptyOverlay,
    tone:
      view.active_actor === null ? 'ember' : heroTone(view, view.active_actor),
    hoverCell: hover,
    reticles: targets.map((target) => ({
      id: target.id,
      cell: target.cell,
      state:
        target.count > 0
          ? 'selected'
          : target === hoveredTarget
            ? 'hover'
            : 'idle'
    })),
    darts: targets
      .filter((target) => target.count > 0)
      .map((target) => ({ id: target.id, count: target.count })),
    focus
  };
}
