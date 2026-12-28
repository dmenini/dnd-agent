import { expect, it } from 'vitest';
import {
  aimDirection,
  blockedCells,
  hitCells,
  isLegalAim,
  legalAimCells
} from '../../../src/map/aim';
import type { AimOption } from '../../../src/protocol/protocol';

function aimOption(overrides: Partial<AimOption>): AimOption {
  return {
    type: 'aim',
    label: 'Aim',
    name: 'Spell',
    cost: 'action',
    spell: 'spell',
    slot: 1,
    template: [],
    aims: {},
    cells: {},
    sculpt_max: 0,
    ...overrides
  };
}

const CONE = aimOption({
  cells: {
    '4,3': [
      [5, 3],
      [6, 3]
    ],
    '5,4': [[5, 5]]
  }
});
const SPHERE = aimOption({
  template: [
    [0, 0],
    [1, 0],
    [0, 1]
  ],
  aims: { '4,4': [], '8,2': [1] }
});

it('hitCells_reads_the_cells_map_for_cones', () => {
  expect(hitCells(CONE, [4, 3])).toEqual([
    [5, 3],
    [6, 3]
  ]);
});

it('hitCells_adds_template_offsets_and_skips_blocked_indexes', () => {
  expect(hitCells(SPHERE, [4, 4])).toEqual([
    [4, 4],
    [5, 4],
    [4, 5]
  ]);
  expect(hitCells(SPHERE, [8, 2])).toEqual([
    [8, 2],
    [8, 3]
  ]);
  expect(blockedCells(SPHERE, [8, 2])).toEqual([[9, 2]]);
});

it('isLegalAim_rejects_cells_not_listed', () => {
  expect(isLegalAim(SPHERE, [4, 4])).toBe(true);
  expect(isLegalAim(CONE, [5, 4])).toBe(true);
  expect(isLegalAim(SPHERE, [0, 0])).toBe(false);
  expect(hitCells(SPHERE, [0, 0])).toEqual([]);
});

it('legalAimCells_parses_keys', () => {
  expect(legalAimCells(SPHERE)).toEqual([
    [4, 4],
    [8, 2]
  ]);
  expect(legalAimCells(CONE)).toEqual([
    [4, 3],
    [5, 4]
  ]);
});

it('aimDirection_points_to_the_neighbour_toward_the_aim', () => {
  expect(aimDirection([3, 3], [3, 3])).toEqual([3, 3]);
  expect(aimDirection([3, 3], [6, 1])).toEqual([4, 2]);
});
