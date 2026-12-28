import { expect, it } from 'vitest';
import type { PendingChoice } from '../../../src/protocol/protocol';
import { buildChips, endTurnChoice } from '../../../src/screen/chips';

const NAMES: Record<string, string> = { wolf_1: 'Wolf 1', wolf_2: 'Wolf 2' };
const nameOf = (id: string) => NAMES[id] ?? id;

function pendingWith(...options: object[]): PendingChoice {
  return { actor: 'aria', kind: 'turn', options } as unknown as PendingChoice;
}

const MOVE = {
  type: 'move',
  cost: 'movement',
  label: 'Move',
  reachable: { '1,1': 5 }
};
const END_TURN = { type: 'end_turn', cost: 'free', label: 'End turn' };
const ATTACK = {
  type: 'attack',
  cost: 'action',
  label: 'Longsword',
  attack: 'longsword',
  targets: ['wolf_1', 'wolf_2'],
  modes: { wolf_2: 'advantage' }
};

it('buildChips_skips_move_and_end_turn', () => {
  const chips = buildChips(pendingWith(MOVE, END_TURN), nameOf, false);
  expect(chips).toEqual([]);
});

it('buildChips_makes_one_chip_per_attack_target', () => {
  const chips = buildChips(pendingWith(ATTACK), nameOf, false);
  expect(chips.map((chip) => chip.label)).toEqual([
    'Longsword · Wolf 1',
    'Longsword · Wolf 2'
  ]);
  expect(chips[0]!.choice).toEqual({
    type: 'attack',
    attack: 'longsword',
    target: 'wolf_1',
    bonus: false,
    reckless: false
  });
  expect(chips[0]!.cost).toBe('action');
});

it('buildChips_carries_the_advantage_mode', () => {
  const chips = buildChips(pendingWith(ATTACK), nameOf, false);
  expect(chips.map((chip) => chip.mode)).toEqual([null, 'advantage']);
});

it('buildChips_has_no_chip_for_a_use_without_targets', () => {
  const use = {
    type: 'use',
    cost: 'bonus_action',
    label: 'Second Wind',
    action: 'second_wind',
    targets: []
  };
  expect(buildChips(pendingWith(use), nameOf, false)).toEqual([]);
});

it('buildChips_keeps_decline_for_a_reaction', () => {
  const decline = { type: 'decline', cost: 'free', label: 'Skip' };
  const opportunity = {
    type: 'opportunity_attack',
    cost: 'reaction',
    label: 'Opportunity attack',
    attack: 'longsword',
    target: 'wolf_1'
  };
  const chips = buildChips(pendingWith(opportunity, decline), nameOf, false);
  expect(chips.map((chip) => chip.choice.type)).toEqual([
    'opportunity_attack',
    'decline'
  ]);
});

it('buildChips_numbers_keys_one_to_nine_then_null', () => {
  const dodges = Array.from({ length: 11 }, () => ({
    type: 'dodge',
    cost: 'action',
    label: 'Dodge'
  }));
  const keys = buildChips(pendingWith(...dodges), nameOf, false).map(
    (chip) => chip.key
  );
  expect(keys).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, null, null]);
});

it.each([
  ['pending is null', null, false],
  ['the fight is over', pendingWith(ATTACK), true]
])('buildChips_is_empty_when_%s', (_name, pending, over) => {
  expect(buildChips(pending, nameOf, over)).toEqual([]);
});

it('endTurnChoice_is_null_without_the_option', () => {
  expect(endTurnChoice(pendingWith(ATTACK))).toBeNull();
  expect(endTurnChoice(pendingWith(END_TURN))).toEqual({ type: 'end_turn' });
  expect(endTurnChoice(null)).toBeNull();
});

it('buildChips_words_the_cost_for_reading', () => {
  const use = {
    type: 'use',
    cost: 'bonus_action',
    label: 'Second Wind',
    action: 'second_wind',
    targets: ['aria']
  };
  expect(buildChips(pendingWith(use), nameOf, false)[0]!.cost).toBe(
    'bonus action'
  );
});

it('buildChips_has_no_chip_for_a_cast_option', () => {
  const cast = {
    type: 'cast',
    cost: 'action',
    label: 'Fire Bolt',
    spell: 'fire_bolt',
    level: 0,
    slots: [],
    target: 'creature',
    targets: ['wolf_1'],
    range_ft: 120
  };
  expect(buildChips(pendingWith(cast), nameOf, false)).toEqual([]);
});

it('buildChips_keeps_cancel_as_a_chip_in_an_aim_step', () => {
  const aim = {
    type: 'aim',
    cost: 'action',
    label: 'Shatter',
    spell: 'shatter',
    slot: 2,
    aims: { '4,4': [] }
  };
  const cancel = { type: 'cancel', cost: 'free', label: 'Cancel' };
  const chips = buildChips(pendingWith(aim, cancel), nameOf, false);
  expect(chips.map((chip) => chip.choice)).toEqual([{ type: 'cancel' }]);
});
