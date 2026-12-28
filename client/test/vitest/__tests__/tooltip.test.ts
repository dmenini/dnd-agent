import { expect, it } from 'vitest';
import type { CastOption } from '../../../src/protocol/protocol';
import type { Chip } from '../../../src/screen/chips';
import { buildTooltip, tooltipTop } from '../../../src/screen/tooltip';
import { makeCreature } from '../factories';

const BURNING_HANDS: CastOption = {
  type: 'cast',
  label: 'Cast Burning Hands',
  name: 'Burning Hands',
  cost: 'action',
  spell: 'burning_hands',
  level: 1,
  slots: [1, 2],
  target: 'area',
  targets: [],
  count: {},
  shape: 'cone',
  size_ft: 15,
  range_ft: 0,
  cures: {},
  creature_types: [],
  cure_conditions: [],
  side: null,
  distinct: false,
  effect: 'damage',
  school: 'evocation',
  description: 'A 15 foot cone of flame bursts from your hands.',
  damage: '3d6 fire',
  heal: null
};

function chipOf(overrides: Partial<Chip>): Chip {
  return {
    key: 1,
    label: 'Burning Hands',
    cost: '',
    mode: null,
    group: 'spell',
    tag: '1st',
    choice: null,
    intent: { kind: 'cast', option: BURNING_HANDS },
    ...overrides
  };
}

const WREN = makeCreature({
  id: 'wren',
  details: {
    resources: { spell_slot_1: 4, spell_slot_2: 2 },
    attacks: [
      {
        id: 'quarterstaff',
        name: 'Quarterstaff',
        to_hit: 2,
        damage: '1d6',
        damage_type: 'bludgeoning',
        kind: 'melee',
        reach_ft: 5,
        normal_range_ft: null
      }
    ]
  } as never
});

it('buildTooltip_for_a_spell_reads_school_damage_and_slots_left', () => {
  const model = buildTooltip(chipOf({}), WREN)!;
  expect(model).toMatchObject({
    kind: 'Spell',
    name: 'Burning Hands',
    subtitle: '1st-level evocation',
    description: 'A 15 foot cone of flame bursts from your hands.',
    status: 'Preview',
    slotsLeft: [
      { level: 1, left: 4 },
      { level: 2, left: 2 }
    ]
  });
  expect(model.fields).toEqual([
    { label: 'Cost', value: 'Action' },
    { label: 'Range', value: 'Self' },
    { label: 'Area', value: '15 ft cone' },
    { label: 'Damage', value: '3d6 fire' }
  ]);
});

it('buildTooltip_for_an_attack_reads_to_hit_and_damage', () => {
  const chip = chipOf({
    label: 'Attack with Quarterstaff',
    group: 'action',
    tag: null,
    intent: {
      kind: 'attack',
      option: {
        type: 'attack',
        label: 'Attack with Quarterstaff',
        cost: 'action',
        attack: 'quarterstaff',
        targets: ['wolf_1'],
        modes: {},
        reckless: false
      }
    }
  });
  const model = buildTooltip(chip, WREN)!;
  expect(model.kind).toBe('Attack');
  expect(model.fields).toContainEqual({ label: 'To hit', value: '+2' });
  expect(model.fields).toContainEqual({
    label: 'Damage',
    value: '1d6 bludgeoning'
  });
  expect(model.slotsLeft).toBeNull();
});

it('buildTooltip_returns_null_for_dash', () => {
  const dash = chipOf({
    label: 'Dash',
    group: 'action',
    tag: null,
    choice: { type: 'dash', cost: 'action' },
    intent: null
  });
  expect(buildTooltip(dash, WREN)).toBeNull();
});

it.each([
  [500, 200, 800, 300],
  [100, 200, 800, 64],
  [790, 200, 800, 588]
])(
  'tooltipTop_for_anchor_bottom_%s_height_%s',
  (bottom, height, windowHeight, top) => {
    expect(tooltipTop(bottom, height, windowHeight)).toBe(top);
  }
);

it('buildTooltip_for_a_heal_spell_shows_the_healing_dice', () => {
  const cureWounds: CastOption = {
    ...BURNING_HANDS,
    spell: 'cure_wounds',
    target: 'creature',
    shape: null,
    size_ft: null,
    effect: 'heal',
    damage: null,
    heal: '1d8 + wis_mod'
  };
  const model = buildTooltip(
    chipOf({ intent: { kind: 'cast', option: cureWounds } }),
    WREN
  )!;
  expect(model.fields.at(-1)).toEqual({
    label: 'Healing',
    value: '1d8 + wis_mod'
  });
  expect(model.fields.some((field) => field.label === 'Damage')).toBe(false);
});
