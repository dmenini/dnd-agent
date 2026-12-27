import type { Cell, PartyView, PendingChoice } from '../protocol/protocol';
import { STRINGS } from '../strings';

/** A unit edge between two grid corners, in cell units. */
export interface Edge {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface CellTactics {
  provokes: string[];
  endsNextTo: string[];
}

export interface MoveContext {
  /** "x,y" → feet to get there. */
  reachable: Map<string, number>;
  /** "x,y" → what a move there provokes and who the hero could attack from there. Only cells with news. */
  tactics: Map<string, CellTactics>;
}

export type CellVerdict =
  | { kind: 'reach'; feet: number; provokes: string[]; endsNextTo: string[] }
  | { kind: 'out' }
  | { kind: 'none' };

export function cellKey(cell: Cell): string {
  return `${cell[0]},${cell[1]}`;
}

/** The reach data of the open move option. Null when moving is not on offer (no move option or not a turn prompt). */
export function moveContext(pending: PendingChoice | null): MoveContext | null {
  if (pending === null || pending.kind !== 'turn') {
    return null;
  }
  const move = pending.options.find((option) => option.type === 'move');
  if (move === undefined || move.type !== 'move') {
    return null;
  }
  const tactics = new Map<string, CellTactics>();
  for (const [key, entry] of Object.entries(move.tactics)) {
    tactics.set(key, {
      provokes: [...entry.provokes],
      endsNextTo: [...new Set(entry.attack_modes.map((mode) => mode.target))]
    });
  }
  return { reachable: new Map(Object.entries(move.reachable)), tactics };
}

/** What a hover on this cell means: in reach, out of reach, or nothing (wall, creature, off the grid, no move on offer). */
export function cellVerdict(
  cell: Cell,
  context: MoveContext | null,
  view: PartyView
): CellVerdict {
  const [x, y] = cell;
  const inside = x >= 0 && y >= 0 && x < view.width && y < view.height;
  const blocked =
    view.walls.some(([wallX, wallY]) => wallX === x && wallY === y) ||
    view.creatures.some(
      ({ position }) => position[0] === x && position[1] === y
    );
  if (context === null || !inside || blocked) {
    return { kind: 'none' };
  }
  const feet = context.reachable.get(cellKey(cell));
  if (feet === undefined) {
    return { kind: 'out' };
  }
  const tactics = context.tactics.get(cellKey(cell));
  return {
    kind: 'reach',
    feet,
    provokes: tactics?.provokes ?? [],
    endsNextTo: tactics?.endsNextTo ?? []
  };
}

const NEIGHBOURS: {
  dx: number;
  dy: number;
  edge: (x: number, y: number) => Edge;
}[] = [
  { dx: 0, dy: -1, edge: (x, y) => ({ x1: x, y1: y, x2: x + 1, y2: y }) },
  {
    dx: 0,
    dy: 1,
    edge: (x, y) => ({ x1: x, y1: y + 1, x2: x + 1, y2: y + 1 })
  },
  { dx: -1, dy: 0, edge: (x, y) => ({ x1: x, y1: y, x2: x, y2: y + 1 }) },
  { dx: 1, dy: 0, edge: (x, y) => ({ x1: x + 1, y1: y, x2: x + 1, y2: y + 1 }) }
];

/**
 * The outline of the reach: an edge for each reachable cell and in-grid neighbour that is not reachable.
 * Cells in `occupied` (creatures standing in or next to the reach) count as part of the region, so the line does not hug them.
 */
export function reachEdges(
  context: MoveContext,
  columns: number,
  rows: number,
  occupied: Cell[] = []
): Edge[] {
  const inRegion = new Set([
    ...context.reachable.keys(),
    ...occupied.map(cellKey)
  ]);
  const edges: Edge[] = [];
  for (const key of context.reachable.keys()) {
    const [x, y] = key.split(',').map(Number) as [number, number];
    for (const { dx, dy, edge } of NEIGHBOURS) {
      const nextX = x + dx;
      const nextY = y + dy;
      const inside =
        nextX >= 0 && nextY >= 0 && nextX < columns && nextY < rows;
      if (inside && !inRegion.has(cellKey([nextX, nextY]))) {
        edges.push(edge(x, y));
      }
    }
  }
  return edges;
}

/** The hover label for a verdict, or null when there is nothing to say. */
export function verdictText(
  verdict: CellVerdict,
  nameOf: (creatureId: string) => string
): string | null {
  if (verdict.kind === 'none') {
    return null;
  }
  if (verdict.kind === 'out') {
    return STRINGS.board.outOfReach;
  }
  const parts = [`${verdict.feet} ft`];
  if (verdict.provokes.length > 0) {
    parts.push(STRINGS.board.provokes(verdict.provokes.map(nameOf).join(', ')));
  }
  if (verdict.endsNextTo.length > 0) {
    parts.push(
      STRINGS.board.endsNextTo(verdict.endsNextTo.map(nameOf).join(', '))
    );
  }
  if (parts.length === 1) {
    parts.push(STRINGS.board.clickToMove);
  }
  return parts.join(' · ');
}
