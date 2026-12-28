import { expect, it } from 'vitest';
import type {
  AimOption,
  MovePreviewMessage,
  PartyView,
  PendingChoice
} from '../../../src/protocol/protocol';
import {
  buildAimOverlay,
  buildCastOverlay,
  buildOverlay,
  emptyOverlay
} from '../../../src/map/overlay';
import {
  emptyState,
  type InteractionState
} from '../../../src/map/interactionState';
import { moveContext } from '../../../src/map/reach';
import type { FoeTarget } from '../../../src/map/targets';
import { makeCreature, makeFoe, makeView } from '../factories';

const VIEW = makeView({
  active_actor: 'bram',
  creatures: [
    makeCreature({ id: 'aria', position: [0, 0] }),
    makeCreature({ id: 'bram', name: 'Bram', position: [1, 1] }),
    makeFoe({ id: 'wolf_1', position: [2, 1] }),
    makeFoe({ id: 'wolf_2', name: 'Wolf 2', position: [3, 2] })
  ]
});
const PENDING = {
  actor: 'bram',
  kind: 'turn',
  options: [
    {
      type: 'move',
      label: 'Move',
      cost: 'movement',
      reachable: { '1,1': 0, '1,2': 5 },
      tactics: {}
    }
  ]
} as unknown as PendingChoice;
const TARGETS: FoeTarget[] = [
  { id: 'wolf_1', cell: [2, 1], chips: [] },
  { id: 'wolf_2', cell: [3, 2], chips: [] }
];

function build(
  overrides: {
    state?: Partial<InteractionState>;
    route?: MovePreviewMessage | null;
    boardFocused?: boolean;
    context?: ReturnType<typeof moveContext>;
  } = {}
) {
  return buildOverlay({
    view: VIEW,
    context:
      overrides.context === undefined
        ? moveContext(PENDING)
        : overrides.context,
    targets: TARGETS,
    state: { ...emptyState([1, 1]), ...overrides.state },
    route: overrides.route ?? null,
    boardFocused: overrides.boardFocused ?? false
  });
}

it('buildOverlay uses the active hero tone', () => {
  expect(build().tone).toBe('verd');
});

it('buildOverlay lists the reach cells and their outline', () => {
  const overlay = build();
  expect(overlay.reachCells).toEqual([
    [1, 1],
    [1, 2]
  ]);
  expect(overlay.reachEdges.length).toBeGreaterThan(0);
});

it('buildOverlay has no reach without a move option', () => {
  const overlay = build({ context: null });
  expect(overlay.reachCells).toEqual([]);
  expect(overlay.reachEdges).toEqual([]);
});

it('buildOverlay marks idle, hover and selected reticles', () => {
  const overlay = build({
    state: { hover: [2, 1], selectedFoe: 'wolf_2' }
  });
  expect(overlay.reticles).toEqual([
    { id: 'wolf_1', cell: [2, 1], state: 'hover', friendly: false },
    { id: 'wolf_2', cell: [3, 2], state: 'selected', friendly: false }
  ]);
  expect(build().reticles.map((reticle) => reticle.state)).toEqual([
    'idle',
    'idle'
  ]);
});

it('buildOverlay shows the focus square only when the board has focus', () => {
  expect(build({ boardFocused: false }).focus).toBeNull();
  expect(build({ boardFocused: true }).focus).toEqual([1, 1]);
});

it('buildOverlay hovers the focus cell when the board has focus and the pointer is away', () => {
  const focused = { focus: [1, 2] as [number, number] };
  expect(build({ boardFocused: true, state: focused }).hoverCell).toEqual([
    1, 2
  ]);
  expect(build({ boardFocused: false, state: focused }).hoverCell).toBeNull();
  expect(
    build({ boardFocused: true, state: { ...focused, hover: [2, 0] } })
      .hoverCell
  ).toEqual([2, 0]);
});

it('buildOverlay route ends at the last path cell', () => {
  const overlay = build({
    route: {
      type: 'move_preview',
      path: [
        [1, 2],
        [2, 2]
      ],
      feet: 10,
      provokes: []
    }
  });
  expect(overlay.route?.destination).toEqual([2, 2]);
  expect(overlay.route?.path).toEqual([
    [1, 2],
    [2, 2]
  ]);
  expect(overlay.route?.provokes).toEqual([]);
});

it('buildOverlay places the provoke marker on the last step next to the provoker', () => {
  // The hero starts at 1,1 beside wolf_1 at 2,1. The path 1,2 then 1,3 leaves its side after 1,2.
  const overlay = build({
    route: {
      type: 'move_preview',
      path: [
        [1, 2],
        [1, 3]
      ],
      feet: 10,
      provokes: ['wolf_1']
    }
  });
  expect(overlay.route?.provokes).toEqual([
    { creatureCell: [2, 1], markerCell: [1, 2] }
  ]);
});

it('buildOverlay falls back to the first step when no step is next to the provoker', () => {
  const overlay = build({
    route: {
      type: 'move_preview',
      path: [
        [0, 2],
        [0, 3]
      ],
      feet: 10,
      provokes: ['wolf_2']
    }
  });
  expect(overlay.route?.provokes[0]?.markerCell).toEqual([0, 2]);
});

it('buildOverlay carries the waypoints and has no route without a reply', () => {
  const overlay = build({ state: { waypoints: [[1, 2]] } });
  expect(overlay.waypoints).toEqual([[1, 2]]);
  expect(overlay.route).toBeNull();
});

it('emptyOverlay draws nothing', () => {
  expect(emptyOverlay.reachCells).toEqual([]);
  expect(emptyOverlay.route).toBeNull();
  expect(emptyOverlay.reticles).toEqual([]);
  expect(emptyOverlay.focus).toBeNull();
});

it('buildOverlay draws no hover on an ally, a wall or a square outside the grid', () => {
  const walled = makeView({
    ...VIEW,
    walls: [[3, 0]]
  } as Partial<PartyView>);
  const hovered = (cell: [number, number]) =>
    buildOverlay({
      view: walled,
      context: moveContext(PENDING),
      targets: TARGETS,
      state: { ...emptyState([1, 1]), hover: cell },
      route: null,
      boardFocused: false
    }).hoverCell;
  expect(hovered([0, 0])).toBeNull();
  expect(hovered([1, 1])).toBeNull();
  expect(hovered([3, 0])).toBeNull();
});

it('buildOverlay keeps the hover on a foe and on a floor square out of reach', () => {
  expect(build({ state: { hover: [2, 1] } }).hoverCell).toEqual([2, 1]);
  expect(build({ state: { hover: [2, 0] } }).hoverCell).toEqual([2, 0]);
});

it('overlay_shows_reticles_only_for_legal_targets_with_dart_counts', () => {
  const overlay = buildCastOverlay({
    view: VIEW,
    targets: [
      { id: 'wolf_1', cell: [2, 1], count: 2, friendly: false },
      { id: 'wolf_2', cell: [3, 2], count: 0, friendly: false },
      { id: 'aria', cell: [1, 1], count: 0, friendly: true }
    ],
    hover: [3, 2],
    focus: null
  });
  expect(overlay.reticles).toEqual([
    { id: 'wolf_1', cell: [2, 1], state: 'selected', friendly: false },
    { id: 'wolf_2', cell: [3, 2], state: 'hover', friendly: false },
    { id: 'aria', cell: [1, 1], state: 'idle', friendly: true }
  ]);
  expect(overlay.darts).toEqual([{ id: 'wolf_1', count: 2 }]);
  expect(overlay.reachCells).toEqual([]);
  expect(overlay.tone).toBe('verd');
});

const SHATTER: AimOption = {
  type: 'aim',
  label: 'Shatter',
  name: 'Shatter',
  cost: 'action',
  spell: 'shatter',
  slot: 2,
  template: [
    [0, 0],
    [1, 0]
  ],
  aims: { '2,1': [], '3,1': [1] },
  cells: {},
  sculpt_max: 2
};

it('overlay_marks_blocked_cells_and_hit_creatures', () => {
  const overlay = buildAimOverlay({
    view: VIEW,
    option: SHATTER,
    aim: { at: [3, 1], sculpt: ['aria'] },
    hover: null,
    focus: null
  });
  expect(overlay.aim).toMatchObject({
    legal: [
      [2, 1],
      [3, 1]
    ],
    hits: [[3, 1]],
    blocked: [[4, 1]],
    pinned: [3, 1],
    ghost: null,
    directions: []
  });
  const preview = buildAimOverlay({
    view: VIEW,
    option: SHATTER,
    aim: { at: null, sculpt: [] },
    hover: [2, 1],
    focus: null
  });
  expect(preview.aim!.hits).toEqual([
    [2, 1],
    [3, 1]
  ]);
  expect(preview.aim!.hitCreatures.map((creature) => creature.id)).toEqual([
    'wolf_1'
  ]);
  expect(preview.aim!.protect).toEqual([]);
});

it('overlay_offers_protect_switches_for_allies_in_the_area', () => {
  const view = makeView({
    active_actor: 'bram',
    pending: {
      actor: 'bram',
      kind: 'aim',
      options: []
    } as unknown as PendingChoice,
    creatures: [
      makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] }),
      makeCreature({ id: 'aria', position: [2, 1] }),
      makeFoe({ id: 'wolf_1', position: [3, 1] })
    ]
  });
  const overlay = buildAimOverlay({
    view,
    option: SHATTER,
    aim: { at: [2, 1], sculpt: ['aria'] },
    hover: null,
    focus: null
  });
  expect(overlay.aim!.protect).toEqual([
    { id: 'aria', on: true, cell: [2, 1] }
  ]);
});

it('overlay_leaves_protected_allies_out_of_the_hit_creatures', () => {
  const view = makeView({
    active_actor: 'bram',
    creatures: [
      makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] }),
      makeCreature({ id: 'aria', position: [2, 1] }),
      makeFoe({ id: 'wolf_1', position: [3, 1] })
    ]
  });
  const build = (sculpt: string[]) =>
    buildAimOverlay({
      view,
      option: SHATTER,
      aim: { at: [2, 1], sculpt },
      hover: null,
      focus: null
    }).aim!.hitCreatures.map((creature) => creature.id);
  expect(build([])).toContain('aria');
  expect(build(['aria'])).not.toContain('aria');
});

it('overlay_says_why_a_cell_is_not_a_legal_aim', () => {
  const caster = makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] });
  const view = makeView({ active_actor: 'bram', creatures: [caster] });
  const hover = (cell: [number, number]) =>
    buildAimOverlay({
      view,
      option: SHATTER,
      aim: { at: null, sculpt: [] },
      hover: cell,
      focus: null,
      rangeFeet: 15
    }).aim!.illegalReason;
  expect(hover([2, 1])).toBeNull();
  expect(hover([2, 2])).toBe('No line of sight');
  expect(hover([9, 9])).toBe('Out of range: 45 ft of 15');
});

it('overlay_takes_the_range_from_the_spell_and_names_occupied_cells', () => {
  const misty: AimOption = {
    ...SHATTER,
    template: [],
    aims: { '2,1': [] },
    sculpt_max: 0
  };
  const view = makeView({
    active_actor: 'bram',
    creatures: [
      makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] }),
      makeCreature({ id: 'aria', position: [3, 1] })
    ]
  });
  const reason = (hover: [number, number], rangeFeet: number | null) =>
    buildAimOverlay({
      view,
      option: misty,
      aim: { at: null, sculpt: [] },
      hover,
      focus: null,
      rangeFeet
    }).aim!.illegalReason;
  expect(reason([8, 0], 30)).toBe('Out of range: 40 ft of 30');
  expect(reason([2, 2], 30)).toBe('No line of sight');
  expect(reason([3, 1], 30)).toBe('Occupied');
  expect(reason([5, 0], 30)).toBe('No line of sight');
});

it('overlay_names_no_range_when_the_spell_range_is_unknown', () => {
  const view = makeView({
    active_actor: 'bram',
    creatures: [makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] })]
  });
  const reason = buildAimOverlay({
    view,
    option: SHATTER,
    aim: { at: null, sculpt: [] },
    hover: [9, 9],
    focus: null
  }).aim!.illegalReason;
  expect(reason).toBeNull();
});

it('overlay_shows_a_ghost_of_the_caster_for_a_cell_spell', () => {
  const misty: AimOption = {
    ...SHATTER,
    template: [],
    aims: { '2,1': [], '3,1': [] },
    sculpt_max: 0
  };
  const overlay = buildAimOverlay({
    view: VIEW,
    option: misty,
    aim: { at: null, sculpt: [] },
    hover: [3, 1],
    focus: null
  });
  expect(overlay.aim).toMatchObject({ ghost: [3, 1], hits: [] });
});

it('overlay_offers_protect_switches_only_for_the_pinned_area', () => {
  const view = makeView({
    active_actor: 'bram',
    pending: {
      actor: 'bram',
      kind: 'aim',
      options: []
    } as unknown as PendingChoice,
    creatures: [
      makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] }),
      makeCreature({ id: 'aria', position: [2, 1] }),
      makeFoe({ id: 'wolf_1', position: [3, 1] })
    ]
  });
  const hoverOnly = buildAimOverlay({
    view,
    option: SHATTER,
    aim: { at: null, sculpt: [] },
    hover: [2, 1],
    focus: null
  });
  expect(hoverOnly.aim!.protect).toEqual([]);
  const pinnedElsewhere = buildAimOverlay({
    view,
    option: SHATTER,
    aim: { at: [3, 1], sculpt: [] },
    hover: [2, 1],
    focus: null
  });
  expect(pinnedElsewhere.aim!.protect).toEqual([]);
});
