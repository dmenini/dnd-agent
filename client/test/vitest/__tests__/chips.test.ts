import { expect, it } from 'vitest';
import type { PendingChoice } from '../../../src/protocol/protocol';
import {
  buildChips,
  endTurnChoice,
  foeChoiceChips,
  offersSummonCommands
} from '../../../src/screen/chips';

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

it('buildChips_makes_one_chip_per_attack', () => {
  const chips = buildChips(pendingWith(ATTACK), nameOf, false);
  expect(chips.map((chip) => chip.label)).toEqual(['Longsword']);
  expect(chips[0]!.choice).toBeNull();
  expect(chips[0]!.intent).toMatchObject({ kind: 'attack' });
  expect(chips[0]!.group).toBe('action');
});

it('buildChips_hides_the_action_cost', () => {
  const dodge = { type: 'dodge', cost: 'action', label: 'Dodge' };
  const bonus = { type: 'dash', cost: 'bonus_action', label: 'Dash' };
  const chips = buildChips(pendingWith(dodge, bonus), nameOf, false);
  expect(chips.map((chip) => chip.cost)).toEqual(['', 'bonus action']);
});

it('buildChips_offers_a_free_use_option_as_a_chip_with_its_cost', () => {
  const reckless = {
    type: 'use',
    cost: 'free',
    label: 'Reckless Attack',
    action: 'reckless_attack',
    targets: ['torva']
  };
  const chips = buildChips(pendingWith(reckless, ATTACK), nameOf, false);
  expect(chips.map((chip) => [chip.label, chip.cost])).toEqual([
    ['Reckless Attack', 'free'],
    ['Longsword', '']
  ]);
  expect(chips[0]!.intent).toMatchObject({ kind: 'use' });
});

const CAST = {
  type: 'cast',
  cost: 'action',
  label: 'Cast Fire Bolt',
  name: 'Fire Bolt',
  spell: 'fire_bolt',
  level: 0,
  slots: [],
  target: 'creature',
  targets: ['wolf_1'],
  range_ft: 120
};

it.each([
  [0, 'cantrip'],
  [1, '1st'],
  [2, '2nd'],
  [3, '3rd'],
  [4, '4th']
])(
  'buildChips_puts_spells_after_actions_with_the_level_tag_%s',
  (level, tag) => {
    const dodge = { type: 'dodge', cost: 'action', label: 'Dodge' };
    const decline = { type: 'decline', cost: 'free', label: 'Skip' };
    const chips = buildChips(
      pendingWith(decline, { ...CAST, level }, ATTACK, dodge),
      nameOf,
      false
    );
    expect(chips.map((chip) => [chip.label, chip.group, chip.key])).toEqual([
      ['Longsword', 'action', 1],
      ['Dodge', 'action', 2],
      ['Fire Bolt', 'spell', 3],
      ['Skip', 'other', 4]
    ]);
    expect(chips[2]!.tag).toBe(tag);
    expect(chips[2]!.intent).toMatchObject({ kind: 'cast' });
  }
);

it('foeChoiceChips_lists_direct_choices_per_foe', () => {
  const use = {
    type: 'use',
    cost: 'bonus_action',
    label: 'Hunters mark',
    action: 'mark',
    targets: ['wolf_1']
  };
  const byFoe = foeChoiceChips(pendingWith(ATTACK, use, CAST));
  expect([...byFoe.keys()]).toEqual(['wolf_1', 'wolf_2']);
  expect(byFoe.get('wolf_1')!.map((chip) => chip.label)).toEqual([
    'Longsword',
    'Hunters mark'
  ]);
  expect(byFoe.get('wolf_2')![0]).toMatchObject({
    mode: 'advantage',
    choice: { type: 'attack', attack: 'longsword', target: 'wolf_2' }
  });
  expect(foeChoiceChips(null).size).toBe(0);
});

it('buildChips_carries_no_mode_on_an_intent_chip', () => {
  const chips = buildChips(pendingWith(ATTACK), nameOf, false);
  expect(chips.map((chip) => chip.mode)).toEqual([null]);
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
  expect(chips.map((chip) => chip.choice?.type)).toEqual([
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
  expect(endTurnChoice(pendingWith(END_TURN))).toEqual({
    type: 'end_turn',
    bonus: false
  });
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
  expect(chips.map((chip) => chip.choice)).toEqual([
    { type: 'cancel', bonus: false }
  ]);
});

it('buildChips_names_an_attack_chip_after_the_weapon_not_the_server_label', () => {
  const attack = { ...ATTACK, label: 'Attack with Longsword' };
  expect(buildChips(pendingWith(attack), nameOf, false)[0]!.label).toBe(
    'Longsword'
  );
});

const SUMMON_ATTACK = {
  type: 'summon_attack',
  cost: 'bonus_action',
  label: 'Spiritual Weapon: Strike',
  summon: 'maren.spiritual_weapon.1',
  attack: 'strike',
  targets: ['wolf_1'],
  modes: {}
};
const SUMMON_MOVE = {
  type: 'summon_move',
  cost: 'free',
  label: 'Move Spiritual Weapon',
  summon: 'maren.spiritual_weapon.1',
  cells: [[2, 2]]
};

it.each([
  ['a summon attack', pendingWith(SUMMON_ATTACK, END_TURN), true],
  ['a summon move', pendingWith(SUMMON_MOVE, END_TURN), true],
  ['no summon option', pendingWith(MOVE, END_TURN), false],
  ['no open prompt', null, false]
])('offersSummonCommands_with_%s', (_name, pending, expected) => {
  expect(offersSummonCommands(pending)).toBe(expected);
});

it('summon_options_give_no_chip_and_keep_end_turn', () => {
  const pending = pendingWith(SUMMON_ATTACK, SUMMON_MOVE, END_TURN);
  expect(buildChips(pending, nameOf, false)).toEqual([]);
  expect(endTurnChoice(pending)).toEqual({ type: 'end_turn', bonus: false });
});
