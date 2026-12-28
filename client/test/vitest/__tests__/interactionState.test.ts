import { expect, it } from 'vitest';
import type { Cell } from '../../../src/protocol/protocol';
import {
  resolveAimClick,
  emptyState,
  MAX_WAYPOINTS,
  moveFocus,
  pressEscape,
  pruneSelection,
  resolveClick,
  routeVia,
  type InteractionState,
  type PreviewStatus
} from '../../../src/map/interactionState';
import type { CellVerdict } from '../../../src/map/reach';
import type { FoeTarget } from '../../../src/map/targets';

const COLUMNS = 4;
const ROWS = 3;
const REACH: CellVerdict = {
  kind: 'reach',
  feet: 5,
  provokes: [],
  endsNextTo: []
};
const OUT: CellVerdict = { kind: 'out' };
const FOE: FoeTarget = { id: 'wolf_1', cell: [2, 1], chips: [] };

function state(overrides: Partial<InteractionState> = {}): InteractionState {
  return { ...emptyState([1, 1]), ...overrides };
}

const FOCUS_CASES: [string, Cell | null, number, number, Cell][] = [
  ['moves right', [1, 1], 1, 0, [2, 1]],
  ['clamps at the left edge', [0, 1], -1, 0, [0, 1]],
  ['clamps at the top edge', [1, 0], 0, -1, [1, 0]],
  ['clamps at the right edge', [COLUMNS - 1, 1], 1, 0, [COLUMNS - 1, 1]],
  ['clamps at the bottom edge', [1, ROWS - 1], 0, 1, [1, ROWS - 1]],
  ['starts from the origin when unset', null, 1, 0, [1, 0]]
];

it.each(FOCUS_CASES)('moveFocus %s', (_name, focus, dx, dy, expected) => {
  expect(moveFocus(state({ focus }), dx, dy, COLUMNS, ROWS).focus).toEqual(
    expected
  );
});

it('pressEscape clears waypoints, then the selection, then nothing', () => {
  const start = state({ waypoints: [[2, 0]], selectedFoe: 'wolf_1' });
  const first = pressEscape(start);
  expect(first.waypoints).toEqual([]);
  expect(first.selectedFoe).toBe('wolf_1');
  const second = pressEscape(first);
  expect(second.selectedFoe).toBeNull();
  expect(pressEscape(second)).toEqual(second);
});

it('pruneSelection drops a foe that is no longer a target', () => {
  const selected = state({ selectedFoe: 'wolf_1' });
  expect(pruneSelection(selected, [FOE]).selectedFoe).toBe('wolf_1');
  expect(pruneSelection(selected, []).selectedFoe).toBeNull();
});

interface ClickCase {
  name: string;
  verdict: CellVerdict;
  foe: FoeTarget | null;
  shift: boolean;
  status: PreviewStatus;
  active: boolean;
  waypoints?: Cell[];
  expected: string;
}

const CLICK_CASES: ClickCase[] = [
  {
    name: 'inactive board',
    verdict: REACH,
    foe: null,
    shift: false,
    status: 'ok',
    active: false,
    expected: 'none'
  },
  {
    name: 'foe cell',
    verdict: { kind: 'none' },
    foe: FOE,
    shift: false,
    status: 'none',
    active: true,
    expected: 'select'
  },
  {
    name: 'foe cell with shift',
    verdict: { kind: 'none' },
    foe: FOE,
    shift: true,
    status: 'none',
    active: true,
    expected: 'select'
  },
  {
    name: 'out of reach',
    verdict: OUT,
    foe: null,
    shift: false,
    status: 'none',
    active: true,
    expected: 'none'
  },
  {
    name: 'plain click in reach',
    verdict: REACH,
    foe: null,
    shift: false,
    status: 'none',
    active: true,
    expected: 'move'
  },
  {
    name: 'plain click after a failed preview',
    verdict: REACH,
    foe: null,
    shift: false,
    status: 'failed',
    active: true,
    expected: 'none'
  },
  {
    name: 'shift click after an ok preview',
    verdict: REACH,
    foe: null,
    shift: true,
    status: 'ok',
    active: true,
    expected: 'waypoint'
  },
  {
    name: 'shift click with no preview',
    verdict: REACH,
    foe: null,
    shift: true,
    status: 'none',
    active: true,
    expected: 'none'
  },
  {
    name: 'shift click after a failed preview',
    verdict: REACH,
    foe: null,
    shift: true,
    status: 'failed',
    active: true,
    expected: 'none'
  },
  {
    name: 'shift click on the newest waypoint again',
    verdict: REACH,
    foe: null,
    shift: true,
    status: 'ok',
    active: true,
    waypoints: [[3, 1]],
    expected: 'none'
  },
  {
    name: 'shift click at the waypoint limit',
    verdict: REACH,
    foe: null,
    shift: true,
    status: 'ok',
    active: true,
    waypoints: Array.from({ length: MAX_WAYPOINTS }, () => [0, 0] as Cell),
    expected: 'none'
  }
];

it.each(CLICK_CASES)('resolveClick: $name', (testCase) => {
  const outcome = resolveClick({
    cell: [3, 1],
    shift: testCase.shift,
    verdict: testCase.verdict,
    foeAtCell: testCase.foe,
    state: state({ waypoints: testCase.waypoints ?? [] }),
    previewStatus: testCase.status,
    active: testCase.active
  });
  expect(outcome.type).toBe(testCase.expected);
});

it('resolveClick move carries the destination and the waypoints', () => {
  const outcome = resolveClick({
    cell: [3, 1],
    shift: false,
    verdict: REACH,
    foeAtCell: null,
    state: state({ waypoints: [[2, 0]] }),
    previewStatus: 'ok',
    active: true
  });
  expect(outcome).toEqual({ type: 'move', to: [3, 1], via: [[2, 0]] });
});

it('resolveClick select names the foe', () => {
  const outcome = resolveClick({
    cell: [2, 1],
    shift: false,
    verdict: { kind: 'none' },
    foeAtCell: FOE,
    state: state(),
    previewStatus: 'none',
    active: true
  });
  expect(outcome).toEqual({ type: 'select', foe: 'wolf_1' });
});

it('routeVia drops a last waypoint that equals the destination', () => {
  expect(
    routeVia(
      [2, 0],
      [
        [1, 0],
        [2, 0]
      ]
    )
  ).toEqual([[1, 0]]);
  expect(routeVia([3, 1], [[2, 0]])).toEqual([[2, 0]]);
});

it.each([
  [
    'a legal cell pins',
    { cell: [4, 4], legal: true, pinned: null },
    { type: 'pin', cell: [4, 4] }
  ],
  [
    'another legal cell moves the pin',
    { cell: [5, 4], legal: true, pinned: [4, 4] },
    { type: 'pin', cell: [5, 4] }
  ],
  [
    'the pinned cell confirms',
    { cell: [4, 4], legal: true, pinned: [4, 4] },
    { type: 'confirm' }
  ],
  [
    'an illegal cell does nothing',
    { cell: [0, 0], legal: false, pinned: [4, 4] },
    { type: 'none' }
  ]
])('resolveAimClick_pins_then_confirms_%s', (_name, input, outcome) => {
  expect(
    resolveAimClick(input as Parameters<typeof resolveAimClick>[0])
  ).toEqual(outcome);
});
