import { expect, it } from 'vitest';
import type { PendingChoice } from '../../../src/protocol/protocol';
import {
  cellVerdict,
  moveContext,
  reachEdges,
  verdictText,
  type CellVerdict
} from '../../../src/map/reach';
import { STRINGS } from '../../../src/strings';
import { makeCreature, makeFoe, makeView } from '../factories';

const NAMES: Record<string, string> = {
  wolf_1: 'Wolf 1',
  bandit_1: 'Bandit 1'
};
const nameOf = (id: string) => NAMES[id] ?? id;

function turnPending(
  moveOverrides: Record<string, unknown> = {},
  kind = 'turn'
): PendingChoice {
  return {
    actor: 'aria',
    kind,
    options: [
      {
        type: 'move',
        label: 'Move',
        cost: 'movement',
        reachable: { '1,1': 0, '2,1': 5, '3,1': 10 },
        tactics: {
          '2,1': {
            provokes: ['wolf_1'],
            attack_modes: [
              { attack: 'longsword', mode: 'advantage', target: 'bandit_1' },
              { attack: 'dagger', mode: 'advantage', target: 'bandit_1' }
            ]
          }
        },
        ...moveOverrides
      },
      { type: 'end_turn', label: 'End turn', cost: 'free' }
    ]
  } as unknown as PendingChoice;
}

const VIEW = makeView({
  walls: [[0, 0]],
  creatures: [makeCreature({ position: [1, 1] }), makeFoe({ position: [0, 2] })]
});

it('moveContext is null without a move option', () => {
  const pending = {
    actor: 'aria',
    kind: 'turn',
    options: [{ type: 'end_turn', label: 'End turn', cost: 'free' }]
  } as unknown as PendingChoice;
  expect(moveContext(pending)).toBeNull();
  expect(moveContext(null)).toBeNull();
});

it('moveContext is null on a reaction prompt', () => {
  expect(moveContext(turnPending({}, 'reaction'))).toBeNull();
});

it('moveContext reads reachable and tactics', () => {
  const context = moveContext(turnPending())!;
  expect(context.reachable.get('3,1')).toBe(10);
  expect(context.tactics.get('2,1')).toEqual({
    provokes: ['wolf_1'],
    endsNextTo: ['bandit_1']
  });
  expect(context.tactics.get('3,1')).toBeUndefined();
});

const VERDICT_CASES: [string, [number, number], CellVerdict['kind']][] = [
  ['reachable floor', [3, 1], 'reach'],
  ['floor out of reach', [3, 2], 'out'],
  ['wall', [0, 0], 'none'],
  ['occupied by a creature', [0, 2], 'none'],
  ['outside the grid', [9, 9], 'none']
];

it.each(VERDICT_CASES)('cellVerdict: %s', (_name, cell, kind) => {
  const context = moveContext(turnPending());
  expect(cellVerdict(cell, context, VIEW).kind).toBe(kind);
});

it('cellVerdict gives feet, provokes and ends-next-to for a reachable cell', () => {
  const context = moveContext(turnPending());
  expect(cellVerdict([2, 1], context, VIEW)).toEqual({
    kind: 'reach',
    feet: 5,
    provokes: ['wolf_1'],
    endsNextTo: ['bandit_1']
  });
});

it('cellVerdict is none without a context', () => {
  expect(cellVerdict([3, 1], null, VIEW)).toEqual({ kind: 'none' });
});

it('reachEdges outlines the reach and skips the grid border', () => {
  const context = moveContext(
    turnPending({ reachable: { '1,1': 0, '2,1': 5 }, tactics: {} })
  )!;
  const edges = reachEdges(context, 4, 3);
  expect(edges).toHaveLength(6);
  const between = edges.filter((edge) => edge.x1 === 2 && edge.x2 === 2);
  expect(between).toHaveLength(0);
});

it('reachEdges leaves out edges on the grid border', () => {
  const context = moveContext(
    turnPending({ reachable: { '0,0': 0 }, tactics: {} })
  )!;
  expect(reachEdges(context, 4, 3)).toHaveLength(2);
});

const TEXT_CASES: [string, CellVerdict, string | null][] = [
  [
    'feet only',
    { kind: 'reach', feet: 10, provokes: [], endsNextTo: [] },
    `10 ft · ${STRINGS.board.clickToMove}`
  ],
  [
    'provokes',
    { kind: 'reach', feet: 20, provokes: ['wolf_1'], endsNextTo: [] },
    '20 ft · provokes Wolf 1'
  ],
  [
    'ends next to',
    { kind: 'reach', feet: 5, provokes: [], endsNextTo: ['bandit_1'] },
    '5 ft · ends next to Bandit 1'
  ],
  [
    'both',
    { kind: 'reach', feet: 20, provokes: ['wolf_1'], endsNextTo: ['bandit_1'] },
    '20 ft · provokes Wolf 1 · ends next to Bandit 1'
  ],
  ['out', { kind: 'out' }, STRINGS.board.outOfReach],
  ['none', { kind: 'none' }, null]
];

it.each(TEXT_CASES)('verdictText: %s', (_name, verdict, expected) => {
  expect(verdictText(verdict, nameOf)).toBe(expected);
});

it('reachEdges draws no edge against a creature standing next to the reach', () => {
  const context = moveContext(
    turnPending({ reachable: { '1,1': 0, '3,1': 5 }, tactics: {} })
  )!;
  const without = reachEdges(context, 4, 3);
  const withCreature = reachEdges(context, 4, 3, [[2, 1]]);
  expect(without).toHaveLength(7);
  expect(withCreature).toHaveLength(5);
});
