import { expect, it } from 'vitest';
import type { CreatureDetails } from '../../../src/protocol/protocol';
import {
  buildSheet,
  pickSheetHero,
  trackSlotMax
} from '../../../src/screen/sheet';
import { makeCreature, makeFoe, makeView } from '../factories';

function details(overrides: Partial<CreatureDetails> = {}): CreatureDetails {
  return {
    hp: 22,
    max_hp: 28,
    ac: 19,
    attacks: [{ name: 'Longsword', to_hit: 5, damage: '1d8 + 3' }],
    resources: { 'Second Wind': 1, 'Action Surge': 1 },
    death_saves: { successes: 0, failures: 0, stable: false },
    ...overrides
  } as unknown as CreatureDetails;
}

const ARIA = makeCreature({ id: 'aria', details: details() });
const BRAM = makeCreature({
  id: 'bram',
  name: 'Bram',
  details: details({ hp: 21 })
});

it('pickSheetHero_prefers_the_active_friendly_actor', () => {
  const view = makeView({ active_actor: 'bram', creatures: [ARIA, BRAM] });
  expect(pickSheetHero(view, 'aria')).toBe('bram');
});

it('pickSheetHero_keeps_the_previous_hero_during_an_npc_turn', () => {
  const view = makeView({
    active_actor: 'wolf_1',
    creatures: [ARIA, BRAM, makeFoe()]
  });
  expect(pickSheetHero(view, 'bram')).toBe('bram');
});

it('pickSheetHero_falls_back_to_the_first_hero_by_id', () => {
  const view = makeView({
    active_actor: 'wolf_1',
    creatures: [BRAM, ARIA, makeFoe()]
  });
  expect(pickSheetHero(view, null)).toBe('aria');
  expect(pickSheetHero(view, 'wolf_1')).toBe('aria');
  expect(pickSheetHero(makeView(), null)).toBeNull();
});

it('buildSheet_reads_hp_ac_and_facts', () => {
  const sheet = buildSheet(makeView({ creatures: [ARIA] }), 'aria')!;
  expect(sheet).toMatchObject({
    id: 'aria',
    name: 'Aria',
    tone: 'ember',
    ac: 19,
    hp: 22,
    maxHp: 28,
    facts: ['Longsword +5 1d8 + 3', 'Second Wind 1', 'Action Surge 1'],
    conditions: []
  });
  expect(sheet.hpPercent).toBeCloseTo(78.57, 1);
});

it('buildSheet_returns_null_without_details', () => {
  const view = makeView({ creatures: [makeCreature({ details: null })] });
  expect(buildSheet(view, 'aria')).toBeNull();
  expect(buildSheet(view, 'nobody')).toBeNull();
});

it('buildSheet_lists_the_other_heroes_and_death_saves_for_a_downed_one', () => {
  const downed = makeCreature({
    id: 'bram',
    name: 'Bram',
    health: 'down',
    details: details({
      hp: 0,
      death_saves: { successes: 1, failures: 2, stable: false }
    })
  });
  const sheet = buildSheet(
    makeView({ creatures: [ARIA, downed, makeFoe()] }),
    'aria'
  )!;
  expect(sheet.party).toEqual([
    {
      id: 'bram',
      name: 'Bram',
      tone: 'verd',
      hp: 0,
      maxHp: 28,
      health: 'down',
      deathSaves: { successes: 1, failures: 2 }
    }
  ]);
});

it.each([
  [40, 28, 100],
  [-3, 28, 0]
])('buildSheet_clamps_hp_%i_of_%i_to_%i_percent', (hp, maxHp, percent) => {
  const hero = makeCreature({ details: details({ hp, max_hp: maxHp }) });
  expect(buildSheet(makeView({ creatures: [hero] }), 'aria')!.hpPercent).toBe(
    percent
  );
});

it('buildSheet_words_resource_ids_for_reading', () => {
  const hero = makeCreature({
    details: details({ resources: { second_wind: 1, action_surge: 0 } })
  });
  const sheet = buildSheet(makeView({ creatures: [hero] }), 'aria')!;
  expect(sheet.facts).toEqual(
    expect.arrayContaining(['Second wind 1', 'Action surge 0'])
  );
  expect(sheet.facts.join('')).not.toMatch(/[\u00b7\u2022\u2014\u2013]/);
});

it('buildSheet_lists_spent_slots', () => {
  const full = makeCreature({
    id: 'wren',
    details: details({ resources: { spell_slot_1: 4, spell_slot_2: 2 } })
  });
  const slotMax = trackSlotMax({}, makeView({ creatures: [full] }));
  const afterCast = makeCreature({
    id: 'wren',
    details: details({ resources: { spell_slot_1: 3, spell_slot_2: 0 } })
  });
  const sheet = buildSheet(
    makeView({ creatures: [afterCast] }),
    'wren',
    slotMax
  )!;
  expect(sheet.slots).toEqual([
    { level: 1, spent: false },
    { level: 1, spent: false },
    { level: 1, spent: false },
    { level: 1, spent: true },
    { level: 2, spent: true },
    { level: 2, spent: true }
  ]);
  expect(sheet.facts.join(' ')).not.toContain('Spell slot');
});
