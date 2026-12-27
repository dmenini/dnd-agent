import { expect, it } from 'vitest';
import type { CreatureView, PartyView } from '../../../src/protocol/protocol';
import { buildScene } from '../../../src/map/scene';

const WIDTH = 4;
const HEIGHT = 3;
const ALL_CELLS: [number, number][] = [];
for (let y = 0; y < HEIGHT; y += 1) {
  for (let x = 0; x < WIDTH; x += 1) {
    ALL_CELLS.push([x, y]);
  }
}

function makeCreature(overrides: Partial<CreatureView> = {}): CreatureView {
  return {
    id: 'aria',
    name: 'Aria',
    kind: 'character',
    party: 'heroes',
    position: [1, 1],
    health: 'unhurt',
    dead: false,
    conditions: [],
    details: null,
    ...overrides
  };
}

function makeView(overrides: Partial<PartyView> = {}): PartyView {
  return {
    party: 'heroes',
    round: 1,
    turn_order: [],
    debug: false,
    active_actor: null,
    width: WIDTH,
    height: HEIGHT,
    walls: [],
    visible_cells: ALL_CELLS,
    party_visible_cells: null,
    creatures: [],
    pending: null,
    outcome: null,
    last_seen: [],
    ...overrides
  } as PartyView;
}

function findCell(view: PartyView, x: number, y: number) {
  return buildScene(view).cells.find((cell) => cell.x === x && cell.y === y)!;
}

it('buildScene_marks_walls_and_fog', () => {
  const view = makeView({ walls: [[0, 0]], visible_cells: [[1, 0]] });
  expect(findCell(view, 0, 0).kind).toBe('wall');
  expect(findCell(view, 1, 0).fog).toBe(false);
  expect(findCell(view, 2, 0).fog).toBe(true);
});

it('buildScene_fogs_everything_when_nothing_is_visible', () => {
  const scene = buildScene(makeView({ visible_cells: [] }));
  expect(scene.cells).toHaveLength(WIDTH * HEIGHT);
  expect(scene.cells.every((cell) => cell.fog)).toBe(true);
});

it('buildScene_adds_shadow_below_and_right_of_walls', () => {
  const view = makeView({ walls: [[1, 0]] });
  expect(findCell(view, 1, 1).shadowTop).toBe(true);
  expect(findCell(view, 2, 0).shadowLeft).toBe(true);
  expect(findCell(view, 1, 2).shadowTop).toBe(false);
  expect(findCell(view, 1, 0).shadowTop).toBe(false);
});

it('buildScene_variant_is_stable', () => {
  const first = buildScene(makeView()).cells.map((cell) => cell.variant);
  const second = buildScene(makeView()).cells.map((cell) => cell.variant);
  expect(first).toEqual(second);
  expect(first.every((variant) => [0, 1, 2].includes(variant))).toBe(true);
});

it('buildScene_assigns_hero_tones_by_sorted_id', () => {
  const view = makeView({
    creatures: [
      makeCreature({ id: 'bram', name: 'Bram', position: [2, 1] }),
      makeCreature({ id: 'aria', name: 'Aria', position: [1, 1] })
    ]
  });
  const tones = Object.fromEntries(
    buildScene(view).tokens.map((token) => [token.id, token.tone])
  );
  expect(tones).toEqual({ aria: 'ember', bram: 'verd' });
});

it('buildScene_highlights_only_the_active_actor', () => {
  const view = makeView({
    active_actor: 'bram',
    creatures: [
      makeCreature({ id: 'aria', position: [1, 1] }),
      makeCreature({ id: 'bram', name: 'Bram', position: [2, 1] })
    ]
  });
  const active = buildScene(view)
    .tokens.filter((token) => token.active)
    .map((token) => token.id);
  expect(active).toEqual(['bram']);
});

it.each([null, 'nobody'])(
  'buildScene_has_no_active_token_when_actor_is_%s',
  (actor) => {
    const view = makeView({
      active_actor: actor,
      creatures: [makeCreature()]
    });
    expect(buildScene(view).tokens.some((token) => token.active)).toBe(false);
  }
);

it.each([
  ['Wolf 2', '2'],
  ['Bandit', 'B']
])('buildScene_labels_foe_%s_as_%s', (name, label) => {
  const view = makeView({
    creatures: [
      makeCreature({
        id: 'foe',
        name,
        kind: 'monster',
        party: 'raiders',
        position: [2, 1]
      })
    ]
  });
  expect(buildScene(view).tokens[0]!.label).toBe(label);
});

it('buildScene_labels_heroes_by_uppercase_initial', () => {
  const view = makeView({ creatures: [makeCreature({ name: 'aria' })] });
  expect(buildScene(view).tokens[0]!.label).toBe('A');
});

it.each([
  ['unhurt', null],
  ['hurt', 'hurt'],
  ['bloodied', 'bloodied'],
  ['near_death', 'near death'],
  ['down', 'down']
] as const)('buildScene_pill_for_health_%s_is_%s', (health, pill) => {
  const view = makeView({ creatures: [makeCreature({ health })] });
  expect(buildScene(view).tokens[0]!.pill).toBe(pill);
});

it('buildScene_omits_dead_monsters_but_keeps_downed_heroes', () => {
  const view = makeView({
    creatures: [
      makeCreature({ id: 'aria', health: 'down', dead: true }),
      makeCreature({
        id: 'wolf_1',
        name: 'Wolf 1',
        kind: 'monster',
        party: 'wolves',
        position: [2, 1],
        health: 'down',
        dead: true
      })
    ]
  });
  const tokens = buildScene(view).tokens;
  expect(tokens.map((token) => token.id)).toEqual(['aria']);
  expect(tokens[0]!.down).toBe(true);
});

it('buildScene_marks_foes_outside_party_sight_as_unseen_in_the_dm_view', () => {
  const view = makeView({
    debug: true,
    visible_cells: ALL_CELLS,
    party_visible_cells: [[1, 1]],
    creatures: [
      makeCreature({ position: [1, 1] }),
      makeCreature({
        id: 'wolf_1',
        name: 'Wolf 1',
        kind: 'monster',
        party: 'wolves',
        position: [3, 2]
      })
    ]
  });
  const unseen = Object.fromEntries(
    buildScene(view).tokens.map((token) => [token.id, token.unseen])
  );
  expect(unseen).toEqual({ aria: false, wolf_1: true });
});

it('buildScene_fogs_cells_outside_party_sight_in_the_dm_view', () => {
  const view = makeView({
    debug: true,
    visible_cells: ALL_CELLS,
    party_visible_cells: [[1, 1]]
  });
  expect(findCell(view, 1, 1).fog).toBe(false);
  expect(findCell(view, 3, 2).fog).toBe(true);
});

it('buildScene_lights_a_wall_next_to_a_visible_floor_cell', () => {
  // The server lists floor cells only in visible_cells; walls are never in it.
  const view = makeView({
    walls: [
      [0, 0],
      [3, 2]
    ],
    visible_cells: [[1, 1]]
  });
  expect(findCell(view, 0, 0).fog).toBe(false);
  expect(findCell(view, 3, 2).fog).toBe(true);
});

it('buildScene_draws_ghosts_from_last_seen', () => {
  const view = makeView({
    last_seen: [{ cell: [3, 2], creature: 'wolf_2', name: 'Wolf 2', round: 2 }]
  });
  const ghost = buildScene(view).tokens[0]!;
  expect(ghost).toMatchObject({
    id: 'ghost:wolf_2',
    x: 3,
    y: 2,
    side: 'foe',
    ghost: true,
    label: '2',
    pill: 'last seen · round 2'
  });
});

it('buildScene_skips_a_ghost_under_a_visible_creature', () => {
  const view = makeView({
    creatures: [
      makeCreature({
        id: 'wolf_2',
        name: 'Wolf 2',
        kind: 'monster',
        party: 'wolves',
        position: [3, 2]
      })
    ],
    last_seen: [{ cell: [3, 2], creature: 'wolf_2', name: 'Wolf 2', round: 2 }]
  });
  expect(buildScene(view).tokens.map((token) => token.id)).toEqual(['wolf_2']);
});
