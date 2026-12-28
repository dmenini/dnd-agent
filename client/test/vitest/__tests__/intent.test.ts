import { expect, it } from 'vitest';
import type { AttackOption, CastOption } from '../../../src/protocol/protocol';
import type { Intent } from '../../../src/screen/chips';
import {
  addTarget,
  beginIntent,
  confirmText,
  type IntentState,
  currentStep,
  needsSlot,
  pickSlot,
  pruneTargets,
  removeTarget,
  slotChoices,
  stepTags
} from '../../../src/screen/intent';
import { makeCreature, makeFoe, makeView } from '../factories';

const VIEW = makeView({
  creatures: [
    makeCreature({ id: 'wren', position: [0, 0] }),
    makeFoe({ id: 'wolf_far', position: [5, 1] }),
    makeFoe({ id: 'wolf_a', position: [2, 2] }),
    makeFoe({ id: 'wolf_b', position: [2, 0] })
  ]
});

function castOption(overrides: Partial<CastOption>): CastOption {
  return {
    type: 'cast',
    label: 'Cast Spell',
    name: 'Spell',
    cost: 'action',
    spell: 'spell',
    level: 0,
    slots: [],
    target: 'creature',
    targets: ['wolf_far', 'wolf_a', 'wolf_b'],
    count: {},
    shape: null,
    size_ft: null,
    range_ft: 60,
    cures: {},
    distinct: false,
    effect: 'damage',
    school: 'evocation',
    description: '',
    damage: null,
    heal: null,
    ...overrides
  };
}

const FIRE_BOLT: Intent = { kind: 'cast', option: castOption({}) };
const MAGIC_MISSILE: Intent = {
  kind: 'cast',
  option: castOption({
    spell: 'magic_missile',
    level: 1,
    slots: [1, 2],
    target: 'creatures',
    count: { 1: 3, 2: 4 }
  })
};
const MISTY_STEP: Intent = {
  kind: 'cast',
  option: castOption({
    spell: 'misty_step',
    level: 2,
    slots: [2],
    target: 'cell'
  })
};
const LONGSWORD: Intent = {
  kind: 'attack',
  option: {
    type: 'attack',
    label: 'Longsword',
    cost: 'action',
    attack: 'longsword',
    targets: ['wolf_far', 'wolf_a'],
    modes: {}
  } as AttackOption
};

function begin(intent: Intent) {
  return beginIntent(intent, VIEW, 'wren');
}

it('beginIntent_skips_slot_for_a_cantrip', () => {
  const state = begin(FIRE_BOLT);
  expect(state.slot).toBeNull();
  expect(needsSlot(state)).toBe(false);
});

it('beginIntent_skips_slot_when_one_level_fits', () => {
  const state = begin(MISTY_STEP);
  expect(state.slot).toBe(2);
  expect(needsSlot(state)).toBe(false);
  expect(needsSlot(begin(MAGIC_MISSILE))).toBe(true);
});

it('beginIntent_preselects_the_nearest_foe_first_in_order_on_a_tie', () => {
  expect(begin(FIRE_BOLT).targets).toEqual(['wolf_a']);
  expect(begin(LONGSWORD).targets).toEqual(['wolf_a']);
  expect(begin(MAGIC_MISSILE).targets).toEqual([]);
});

it('slotChoices_marks_spent_levels_unusable', () => {
  const state = begin({
    kind: 'cast',
    option: { ...MAGIC_MISSILE.option, slots: [2] } as CastOption
  });
  expect(slotChoices(state, { spell_slot_1: 0, spell_slot_2: 2 })).toEqual([
    { level: 1, left: 0, usable: false, darts: 3 },
    { level: 2, left: 2, usable: true, darts: 4 }
  ]);
});

it('addTarget_adds_a_second_dart_on_the_same_foe', () => {
  const state = addTarget(
    addTarget({ ...begin(MAGIC_MISSILE), slot: 1 }, 'wolf_a'),
    'wolf_a'
  );
  expect(state.targets).toEqual(['wolf_a', 'wolf_a']);
});

it('addTarget_stops_at_the_count', () => {
  let state: IntentState = { ...begin(MAGIC_MISSILE), slot: 1 };
  for (const id of ['wolf_a', 'wolf_b', 'wolf_far', 'wolf_a']) {
    state = addTarget(state, id);
  }
  expect(state.targets).toEqual(['wolf_a', 'wolf_b', 'wolf_far']);
});

it('addTarget_replaces_the_target_when_one_is_needed', () => {
  expect(addTarget(begin(FIRE_BOLT), 'wolf_far').targets).toEqual(['wolf_far']);
});

it('removeTarget_drops_one_dart', () => {
  const state = {
    ...begin(MAGIC_MISSILE),
    slot: 1,
    targets: ['wolf_a', 'wolf_b', 'wolf_a']
  };
  expect(removeTarget(state, 'wolf_a').targets).toEqual(['wolf_a', 'wolf_b']);
});

it('confirmText_reports_missing_darts', () => {
  const state = {
    ...begin(MAGIC_MISSILE),
    slot: 1,
    targets: ['wolf_a', 'wolf_b']
  };
  expect(confirmText(state)).toEqual({ choice: null, missing: 1 });
});

it('confirmText_builds_a_cast_choice_when_exact', () => {
  const state = {
    ...begin(MAGIC_MISSILE),
    slot: 1,
    targets: ['wolf_a', 'wolf_a', 'wolf_b']
  };
  expect(confirmText(state)).toEqual({
    choice: {
      type: 'cast',
      spell: 'magic_missile',
      slot: 1,
      targets: ['wolf_a', 'wolf_a', 'wolf_b']
    },
    missing: 0
  });
});

it.each([
  [
    'an attack',
    LONGSWORD,
    { type: 'attack', attack: 'longsword', target: 'wolf_a' }
  ],
  [
    'a cantrip',
    FIRE_BOLT,
    { type: 'cast', spell: 'spell', slot: null, targets: ['wolf_a'] }
  ],
  [
    'a cell spell',
    MISTY_STEP,
    { type: 'cast', spell: 'misty_step', slot: 2, targets: [] }
  ]
])('confirmText_builds_the_choice_for_%s', (_name, intent, choice) => {
  expect(confirmText(begin(intent))).toEqual({ choice, missing: 0 });
});

it('confirmText_waits_for_a_slot_when_a_level_must_be_chosen', () => {
  expect(confirmText(begin(MAGIC_MISSILE)).choice).toBeNull();
});

it('pruneTargets_drops_foes_no_longer_legal', () => {
  const state = {
    ...begin(MAGIC_MISSILE),
    slot: 1,
    targets: ['wolf_a', 'wolf_b', 'wolf_a']
  };
  expect(pruneTargets(state, ['wolf_b']).targets).toEqual(['wolf_b']);
  expect(pruneTargets(state, ['wolf_a', 'wolf_b'])).toBe(state);
});

it('stepTags_marks_done_current_later', () => {
  const open = begin(MAGIC_MISSILE);
  expect(currentStep(open)).toBe('slot');
  expect(stepTags(open)).toEqual([
    { name: 'slot', status: 'current' },
    { name: 'targets', status: 'later' },
    { name: 'confirm', status: 'later' }
  ]);
  expect(stepTags({ ...open, slot: 1 })).toEqual([
    { name: 'slot', status: 'done' },
    { name: 'targets', status: 'current' },
    { name: 'confirm', status: 'later' }
  ]);
  expect(stepTags(begin(LONGSWORD)).map((tag) => tag.name)).toEqual([
    'targets',
    'confirm'
  ]);
  expect(stepTags(begin(MISTY_STEP)).map((tag) => tag.name)).toEqual([
    'aim',
    'confirm'
  ]);
});

it('pickSlot_keeps_a_target_the_player_picked_while_it_is_still_legal', () => {
  const bolt: Intent = {
    kind: 'cast',
    option: castOption({ level: 1, slots: [1, 2], target: 'creature' })
  };
  const moved = addTarget(beginIntent(bolt, VIEW, 'wren'), 'wolf_far');
  expect(pickSlot(moved, 2).targets).toEqual(['wolf_far']);
});

it('pickSlot_falls_back_to_the_nearest_foe_when_no_target_is_left_or_legal', () => {
  const bolt: Intent = {
    kind: 'cast',
    option: castOption({ level: 1, slots: [1, 2], target: 'creature' })
  };
  const state = beginIntent(bolt, VIEW, 'wren');
  expect(pickSlot({ ...state, targets: [] }, 2).targets).toEqual(['wolf_a']);
  expect(pickSlot({ ...state, targets: ['gone'] }, 2).targets).toEqual([
    'wolf_a'
  ]);
});
