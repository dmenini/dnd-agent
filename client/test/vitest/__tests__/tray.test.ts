import { expect, it } from 'vitest';
import type {
  AimOption,
  CastOption,
  PendingChoice
} from '../../../src/protocol/protocol';
import type { Intent } from '../../../src/screen/chips';
import { beginIntent } from '../../../src/screen/intent';
import { trayForAim, trayForIntent } from '../../../src/screen/tray';
import { makeCreature, makeFoe, makeView } from '../factories';

const CAST_OPTION: CastOption = {
  type: 'cast',
  label: 'Cast Magic Missile',
  name: 'Magic Missile',
  cost: 'action',
  spell: 'magic_missile',
  level: 1,
  slots: [1, 2],
  target: 'creatures',
  targets: ['wolf_1', 'wolf_2'],
  count: { 1: 3, 2: 4 },
  shape: null,
  size_ft: null,
  range_ft: 120,
  cures: {},
  creature_types: [],
  cure_conditions: [],
  side: 'enemy',
  distinct: false,
  effect: 'damage',
  school: 'evocation',
  description: '',
  damage: '1d4 + 1 force',
  heal: null
};
const MAGIC_MISSILE: Intent = { kind: 'cast', option: CAST_OPTION };
const VIEW = makeView({
  pending: {
    actor: 'wren',
    kind: 'turn',
    options: []
  } as unknown as PendingChoice,
  creatures: [
    makeCreature({
      id: 'wren',
      name: 'Wren',
      details: {
        resources: { spell_slot_1: 4, spell_slot_2: 2 }
      } as never
    }),
    makeFoe({ id: 'wolf_1', name: 'Wolf 1' }),
    makeFoe({ id: 'wolf_2', name: 'Wolf 2' })
  ]
});
const nameOf = (id: string) => (id === 'wolf_1' ? 'Wolf 1' : 'Wolf 2');

it('trayForIntent_lists_slots_with_dart_counts', () => {
  const model = trayForIntent(
    beginIntent(MAGIC_MISSILE, VIEW, 'wren'),
    VIEW,
    nameOf
  );
  expect(model.slots).toEqual([
    {
      level: 1,
      title: 'Level 1',
      sub: '3 darts, 4 left',
      usable: true,
      selected: false
    },
    {
      level: 2,
      title: 'Level 2',
      sub: '4 darts, 2 left',
      usable: true,
      selected: false
    }
  ]);
  expect(model.steps.map((step) => step.status)).toEqual([
    'current',
    'later',
    'later'
  ]);
  expect(model.facts).toEqual(['Level 1', '1d4 + 1 force']);
});

it('trayForIntent_disables_confirm_and_says_how_many_darts_are_missing', () => {
  const state = {
    ...beginIntent(MAGIC_MISSILE, VIEW, 'wren'),
    slot: 1,
    targets: ['wolf_1', 'wolf_2']
  };
  const model = trayForIntent(state, VIEW, nameOf);
  expect(model.confirm).toEqual({ label: 'Pick 1 more dart', enabled: false });
  expect(model.steps.map((step) => step.name)).toEqual([
    'Level 1',
    'Targets 2 of 3',
    'Cast'
  ]);
  expect(model.slots).toBeNull();
  expect(model.picks.map((pick) => pick.label)).toEqual(['Wolf 1', 'Wolf 2']);
  expect(model.backLabel).toBe('Back');
});

it('trayForIntent_names_the_target_on_an_attack_confirm', () => {
  const longsword: Intent = {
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
  };
  const model = trayForIntent(
    beginIntent(longsword, VIEW, 'wren'),
    VIEW,
    nameOf
  );
  expect(model.confirm).toEqual({ label: 'Attack Wolf 1', enabled: true });
  expect(model.title).toBe('Quarterstaff');
});

const SHATTER: AimOption = {
  type: 'aim',
  label: 'Aim the area',
  name: 'Shatter',
  cost: 'action',
  spell: 'shatter',
  slot: 2,
  template: [[0, 0]],
  aims: { '4,4': [] },
  cells: {},
  sculpt_max: 3
};

it('trayForAim_enables_confirm_only_with_a_legal_cell', () => {
  expect(trayForAim(SHATTER, { at: null, sculpt: [] }, null).confirm).toEqual({
    label: 'Click the map to aim',
    enabled: false
  });
  expect(
    trayForAim(SHATTER, { at: [0, 0], sculpt: [] }, null).confirm.enabled
  ).toBe(false);
  const set = trayForAim(SHATTER, { at: [4, 4], sculpt: ['aria'] }, null);
  expect(set.confirm).toEqual({ label: 'Cast Shatter', enabled: true });
  expect(set.sculpt).toEqual({ used: 1, max: 3 });
  expect(set.steps.map((step) => step.name)).toEqual([
    'Level 2',
    'Aim set',
    'Cast'
  ]);
});

it('trayForAim_back_label_is_cancel', () => {
  expect(trayForAim(SHATTER, { at: null, sculpt: [] }, null).backLabel).toBe(
    'Cancel'
  );
});

it('trayForAim_names_the_spell_from_the_server_name', () => {
  expect(trayForAim(SHATTER, { at: null, sculpt: [] }, null).title).toBe(
    'Shatter'
  );
});

it('trayForIntent_says_up_to_for_a_distinct_spell_and_confirms_with_one_pick', () => {
  const bless: Intent = {
    kind: 'cast',
    option: { ...CAST_OPTION, distinct: true, count: { 1: 3 } }
  };
  const base = { ...beginIntent(bless, VIEW, 'wren'), slot: 1 };
  const empty = trayForIntent(base, VIEW, nameOf);
  expect(empty.confirm).toEqual({
    label: 'Pick up to 3 targets',
    enabled: false
  });
  const picked = trayForIntent({ ...base, targets: ['wolf_1'] }, VIEW, nameOf);
  expect(picked.confirm.enabled).toBe(true);
  expect(picked.steps.map((step) => step.name)).toContain('Targets 1, up to 3');
});

it('trayForIntent_lists_condition_chips_only_when_the_target_bears_several', () => {
  const restoration = (conditions: string[]): Intent => ({
    kind: 'cast',
    option: {
      ...CAST_OPTION,
      target: 'creature',
      slots: [2],
      targets: ['wolf_1'],
      cures: { wolf_1: conditions },
      cure_conditions: ['blinded', 'poisoned']
    }
  });
  const several = beginIntent(
    restoration(['blinded', 'poisoned']),
    VIEW,
    'wren'
  );
  const model = trayForIntent(several, VIEW, nameOf);
  expect(model.conditions).toEqual([
    { id: 'blinded', label: 'Blinded', selected: false },
    { id: 'poisoned', label: 'Poisoned', selected: false }
  ]);
  expect(model.confirm).toEqual({ label: 'Pick a condition', enabled: false });
  const single = beginIntent(restoration(['poisoned']), VIEW, 'wren');
  expect(trayForIntent(single, VIEW, nameOf).conditions).toBeNull();
  expect(trayForIntent(single, VIEW, nameOf).confirm.enabled).toBe(true);
});

it.each([[{ 1: 1, 2: 2 }, ['1 target, 4 left', 'Up to 2 targets, 2 left']]])(
  'trayForIntent_slot_step_of_a_distinct_spell_counts_targets_not_darts_%#',
  (count, subs) => {
    const holdPerson: Intent = {
      kind: 'cast',
      option: { ...CAST_OPTION, distinct: true, count }
    };
    const model = trayForIntent(
      beginIntent(holdPerson, VIEW, 'wren'),
      VIEW,
      nameOf
    );
    expect(model.slots?.map((slot) => slot.sub)).toEqual(subs);
  }
);
