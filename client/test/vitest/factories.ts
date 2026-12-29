import type { CreatureView, PartyView } from '../../src/protocol/protocol';

export const WIDTH = 4;
export const HEIGHT = 3;
export const ALL_CELLS: [number, number][] = [];
for (let y = 0; y < HEIGHT; y += 1) {
  for (let x = 0; x < WIDTH; x += 1) {
    ALL_CELLS.push([x, y]);
  }
}

export function makeCreature(
  overrides: Partial<CreatureView> = {}
): CreatureView {
  return {
    id: 'aria',
    name: 'Aria',
    kind: 'character',
    creature_type: 'humanoid',
    party: 'heroes',
    position: [1, 1],
    health: 'unhurt',
    dead: false,
    conditions: [],
    details: null,
    summon_owner: null,
    control: null,
    ...overrides
  };
}

export function makeFoe(overrides: Partial<CreatureView> = {}): CreatureView {
  return makeCreature({
    id: 'wolf_1',
    name: 'Wolf 1',
    kind: 'monster',
    creature_type: 'beast',
    party: 'wolves',
    position: [2, 1],
    ...overrides
  });
}

export function makeView(overrides: Partial<PartyView> = {}): PartyView {
  return {
    party: 'heroes',
    round: 1,
    turn_order: [],
    debug: false,
    active_actor: null,
    width: WIDTH,
    height: HEIGHT,
    walls: [],
    concealed: [],
    visible_cells: ALL_CELLS,
    party_visible_cells: null,
    creatures: [],
    pending: null,
    outcome: null,
    last_seen: [],
    ...overrides
  } as PartyView;
}
