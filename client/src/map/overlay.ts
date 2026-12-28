import type {
  AimOption,
  Cell,
  MovePreviewMessage,
  PartyView
} from '../protocol/protocol';
import { STRINGS } from '../strings';
import { blockedCells, hitCells, isLegalAim, legalAimCells } from './aim';
import { heroTone, isFriendly, type Tone } from '../screen/creatures';
import type { InteractionState } from './interactionState';
import { cellVerdict, reachEdges, type Edge, type MoveContext } from './reach';
import type { FoeTarget } from './targets';

export type ReticleState = 'idle' | 'hover' | 'selected';

export interface OverlayRoute {
  path: Cell[];
  destination: Cell;
  provokes: { creatureCell: Cell; markerCell: Cell }[];
}

/** The aim step of an area or cell spell, as the board draws it. */
export interface OverlayAim {
  legal: Cell[];
  hits: Cell[];
  blocked: Cell[];
  pinned: Cell | null;
  ghost: Cell | null;
  directions: { cell: Cell; active: boolean }[];
  hitCreatures: { id: string; cell: Cell }[];
  protect: { id: string; on: boolean; cell: Cell }[];
  illegalReason: string | null;
}

/** Everything the board draws on top of the map: reach, route, reticles and the focus square. */
export interface Overlay {
  tone: Tone;
  reachCells: Cell[];
  reachEdges: Edge[];
  route: OverlayRoute | null;
  waypoints: Cell[];
  hoverCell: Cell | null;
  /** A friendly reticle (an ally or the caster) is drawn in the hero tone, a foe reticle in bone. */
  reticles: {
    id: string;
    cell: Cell;
    state: ReticleState;
    friendly: boolean;
  }[];
  /** Darts picked per foe while casting; the board draws a count badge on each. */
  darts: { id: string; count: number }[];
  aim: OverlayAim | null;
  /** The area of a spell just cast; the board keeps a faint outline on it for a moment. */
  afterCast: Cell[];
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
  aim: null,
  afterCast: [],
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
      friendly: false,
      state:
        target.id === state.selectedFoe
          ? 'selected'
          : sameCell(hoverCell, target.cell)
            ? 'hover'
            : 'idle'
    })),
    darts: [],
    aim: null,
    afterCast: [],
    focus: boardFocused ? state.focus : null
  };
}

/** The overlay while an intent is open: reticles only on legal targets, with the darts picked on each. */
export function buildCastOverlay(input: {
  view: PartyView;
  targets: { id: string; cell: Cell; count: number; friendly?: boolean }[];
  hover: Cell | null;
  focus: Cell | null;
  /** Show the dart count on each pick; only a spell with several darts needs it. */
  showDarts?: boolean;
}): Overlay {
  const { view, targets, hover, focus, showDarts = true } = input;
  const hoveredTarget = targets.find((target) => sameCell(target.cell, hover));
  return {
    ...emptyOverlay,
    tone:
      view.active_actor === null ? 'ember' : heroTone(view, view.active_actor),
    hoverCell: hover,
    reticles: targets.map((target) => ({
      id: target.id,
      cell: target.cell,
      friendly: target.friendly ?? false,
      state:
        target.count > 0
          ? 'selected'
          : target === hoveredTarget
            ? 'hover'
            : 'idle'
    })),
    darts: targets
      .filter((target) => showDarts && target.count > 0)
      .map((target) => ({ id: target.id, count: target.count })),
    focus
  };
}

function distanceFeet(from: Cell, to: Cell): number {
  return 5 * Math.max(Math.abs(from[0] - to[0]), Math.abs(from[1] - to[1]));
}

function illegalReasonFor(
  option: AimOption,
  caster: Cell,
  hover: Cell,
  legal: Cell[],
  rangeFeet: number | null,
  occupied: boolean
): string | null {
  if (Object.keys(option.aims).length === 0 || isLegalAim(option, hover)) {
    return null;
  }
  const feet = distanceFeet(caster, hover);
  if (rangeFeet !== null && rangeFeet > 0 && feet > rangeFeet) {
    return STRINGS.board.outOfRange(feet, rangeFeet);
  }
  if (occupied && option.template.length === 0) {
    return STRINGS.board.occupied;
  }
  // Without the spell range the reason is unknown, so no range is quoted.
  return rangeFeet === null ? null : STRINGS.board.noLineOfSight;
}

/** The overlay at the aim step: legal cells, the area under the pointer or the pinned cell, and who it hits. */
export function buildAimOverlay(input: {
  view: PartyView;
  option: AimOption;
  aim: { at: Cell | null; sculpt: string[] };
  hover: Cell | null;
  focus: Cell | null;
  /** The range of the cast option in feet, when known. */
  rangeFeet?: number | null;
}): Overlay {
  const { view, option, aim, hover, focus } = input;
  const rangeFeet = input.rangeFeet ?? null;
  const casterId = view.pending?.actor ?? view.active_actor;
  const caster = view.creatures.find((creature) => creature.id === casterId);
  const legal = legalAimCells(option);
  const previewed =
    hover !== null && isLegalAim(option, hover) ? hover : aim.at;
  const hits = previewed === null ? [] : hitCells(option, previewed);
  const inArea = (cell: Cell) => hits.some((hit) => sameCell(hit, cell));
  const casterCell = caster?.position ?? null;
  const fromSelf =
    casterCell !== null &&
    legal.length > 0 &&
    Object.keys(option.cells).length > 0 &&
    legal.every(
      (cell) =>
        Math.max(
          Math.abs(cell[0] - casterCell[0]),
          Math.abs(cell[1] - casterCell[1])
        ) <= 1
    );
  const creaturesInArea = view.creatures.filter(
    (creature) => !creature.dead && inArea(creature.position)
  );
  const pinnedHits = aim.at === null ? [] : hitCells(option, aim.at);
  const inPinnedArea = (cell: Cell) =>
    pinnedHits.some((hit) => sameCell(hit, cell));
  return {
    ...emptyOverlay,
    tone: caster ? heroTone(view, caster.id) : 'ember',
    hoverCell: hover,
    aim: {
      legal: fromSelf ? [] : legal,
      hits,
      blocked: previewed === null ? [] : blockedCells(option, previewed),
      pinned: aim.at,
      ghost:
        previewed !== null &&
        option.template.length === 0 &&
        Object.keys(option.aims).length > 0
          ? previewed
          : null,
      directions: fromSelf
        ? legal.map((cell) => ({
            cell,
            active: previewed !== null && sameCell(cell, previewed)
          }))
        : [],
      hitCreatures: creaturesInArea
        .filter((creature) => !aim.sculpt.includes(creature.id))
        .map((creature) => ({
          id: creature.id,
          cell: creature.position
        })),
      protect:
        option.sculpt_max > 0
          ? view.creatures
              .filter(
                (creature) =>
                  !creature.dead &&
                  inPinnedArea(creature.position) &&
                  isFriendly(view, creature) &&
                  creature.id !== casterId
              )
              .map((creature) => ({
                id: creature.id,
                on: aim.sculpt.includes(creature.id),
                cell: creature.position
              }))
          : [],
      illegalReason:
        hover !== null && casterCell !== null
          ? illegalReasonFor(
              option,
              casterCell,
              hover,
              legal,
              rangeFeet,
              view.creatures.some(
                (creature) =>
                  !creature.dead && sameCell(creature.position, hover)
              )
            )
          : null
    },
    focus
  };
}
