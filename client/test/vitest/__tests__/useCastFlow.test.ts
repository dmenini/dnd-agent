import { nextTick, ref } from 'vue';
import { expect, it, vi } from 'vitest';
import { AFTER_CAST_MS } from '../../../src/screen/useCastFlow';
import type {
  Choice,
  PartyView,
  PendingChoice
} from '../../../src/protocol/protocol';
import { buildChips } from '../../../src/screen/chips';
import { useCastFlow } from '../../../src/screen/useCastFlow';
import { makeCreature, makeFoe, makeView } from '../factories';

function turn(...options: object[]): PendingChoice {
  return { actor: 'wren', kind: 'turn', options } as unknown as PendingChoice;
}

function castOption(overrides: object = {}): object {
  return {
    type: 'cast',
    cost: 'action',
    label: 'Cast Magic Missile',
    name: 'Magic Missile',
    spell: 'magic_missile',
    level: 1,
    slots: [1],
    target: 'creatures',
    targets: ['wolf_1', 'wolf_2'],
    count: { 1: 3 },
    shape: null,
    size_ft: null,
    range_ft: 120,
    school: 'evocation',
    description: '',
    damage: '1d4 + 1 force',
    cures: {},
    creature_types: [],
    cure_conditions: [],
    side: 'enemy',
    distinct: false,
    effect: 'damage',
    heal: null,
    ...overrides
  };
}

const DODGE = { type: 'dodge', cost: 'action', label: 'Dodge' };
const VIEW = makeView({
  party: 'heroes',
  active_actor: 'wren',
  creatures: [
    makeCreature({ id: 'wren', name: 'Wren', position: [0, 0] }),
    makeFoe({ id: 'wolf_1', name: 'Wolf 1', position: [2, 0] }),
    makeFoe({ id: 'wolf_2', name: 'Wolf 2', position: [3, 0] })
  ]
});

function setup(pendingValue: PendingChoice = turn(castOption(), DODGE)) {
  const view = ref<PartyView | null>({ ...VIEW, pending: pendingValue });
  const pending = ref<PendingChoice | null>(pendingValue);
  const promptId = ref<number | null>(1);
  const chosen: Choice[] = [];
  const socket = { open: true };
  const choose = vi.fn((choice: Choice) => {
    chosen.push(choice);
    return socket.open;
  });
  const lastError = ref<unknown>(null);
  const nameOf = ref((id: string) => id);
  const flow = useCastFlow({
    view,
    pending,
    promptId,
    nameOf,
    choose,
    lastError
  });
  const chips = () => buildChips(pending.value, nameOf.value, false);
  return {
    flow,
    view,
    pending,
    promptId,
    chosen,
    choose,
    chips,
    socket,
    lastError
  };
}

it('begin_starts_an_intent_for_a_cast_chip', () => {
  const { flow, chips, choose } = setup();
  flow.begin(chips().find((chip) => chip.label === 'Magic Missile')!);
  expect(flow.mode.value).toBe('intent');
  expect(flow.state.value?.slot).toBe(1);
  expect(choose).not.toHaveBeenCalled();
});

it('begin_sends_a_direct_choice_chip_at_once', () => {
  const { flow, chips, chosen } = setup();
  flow.begin(chips().find((chip) => chip.label === 'Dodge')!);
  expect(chosen).toEqual([{ type: 'dodge', cost: 'action' }]);
  expect(flow.mode.value).toBe('idle');
});

it('clickFoe_adds_a_dart_and_confirm_sends_the_cast_choice', () => {
  const { flow, chips, chosen } = setup();
  flow.begin(chips()[1]!);
  flow.clickFoe('wolf_1');
  flow.clickFoe('wolf_1');
  expect(flow.tray.value?.confirm).toEqual({
    label: 'Pick 1 more dart',
    enabled: false
  });
  flow.confirm();
  expect(chosen).toEqual([]);
  flow.clickFoe('wolf_2');
  flow.confirm();
  expect(chosen).toEqual([
    {
      type: 'cast',
      spell: 'magic_missile',
      slot: 1,
      targets: ['wolf_1', 'wolf_1', 'wolf_2'],
      condition: null
    }
  ]);
  expect(flow.mode.value).toBe('idle');
});

it('clickFoe_ignores_a_foe_that_is_not_a_legal_target', () => {
  const { flow, chips } = setup();
  flow.begin(chips()[1]!);
  flow.clickFoe('wolf_9');
  expect(flow.state.value?.targets).toEqual([]);
});

it('contextFoe_removes_a_dart', () => {
  const { flow, chips } = setup();
  flow.begin(chips()[1]!);
  flow.clickFoe('wolf_1');
  flow.clickFoe('wolf_1');
  flow.contextFoe('wolf_1');
  expect(flow.state.value?.targets).toEqual(['wolf_1']);
});

it('promptId_change_resets_the_intent', async () => {
  const { flow, chips, promptId } = setup();
  flow.begin(chips()[1]!);
  expect(flow.mode.value).toBe('intent');
  promptId.value = 2;
  await nextTick();
  expect(flow.mode.value).toBe('idle');
});

it('legal_targets_prune_when_a_foe_leaves_the_option', async () => {
  const { flow, chips, pending } = setup();
  flow.begin(chips()[1]!);
  flow.clickFoe('wolf_1');
  flow.clickFoe('wolf_2');
  pending.value = turn(castOption({ targets: ['wolf_2'] }), DODGE);
  await nextTick();
  expect(flow.legalTargets.value).toEqual(['wolf_2']);
  expect(flow.state.value?.targets).toEqual(['wolf_2']);
});

it('the_intent_ends_when_its_option_is_no_longer_offered', async () => {
  const { flow, chips, pending } = setup();
  flow.begin(chips()[1]!);
  pending.value = turn(DODGE);
  await nextTick();
  expect(flow.mode.value).toBe('idle');
});

it('an_area_cast_with_one_slot_level_is_sent_without_a_confirm_click', () => {
  const shatter = castOption({
    spell: 'shatter',
    name: 'Shatter',
    level: 2,
    slots: [2],
    target: 'area',
    targets: [],
    count: {},
    shape: 'sphere',
    size_ft: 10
  });
  const { flow, chips, chosen } = setup(turn(shatter));
  flow.begin(chips()[0]!);
  expect(chosen).toEqual([
    { type: 'cast', spell: 'shatter', slot: 2, targets: [], condition: null }
  ]);
});

it('back_steps_to_the_slot_step_and_then_closes_the_intent', () => {
  const { flow, chips } = setup(
    turn(castOption({ slots: [1, 2], count: { 1: 3, 2: 4 } }))
  );
  flow.begin(chips()[0]!);
  flow.pickSlot(2);
  expect(flow.state.value?.slot).toBe(2);
  flow.back();
  expect(flow.state.value?.slot).toBeNull();
  flow.back();
  expect(flow.mode.value).toBe('idle');
});

const SHATTER_AIM = {
  type: 'aim',
  cost: 'action',
  label: 'Shatter',
  name: 'Shatter',
  spell: 'shatter',
  slot: 2,
  template: [[0, 0]],
  aims: { '2,0': [], '3,0': [] },
  cells: {},
  sculpt_max: 2
};
const CANCEL = { type: 'cancel', cost: 'free', label: 'Cancel' };

function aimSetup() {
  return setup({
    actor: 'wren',
    kind: 'aim',
    options: [SHATTER_AIM, CANCEL]
  } as unknown as PendingChoice);
}

it('clickAimCell_on_an_illegal_cell_sends_nothing', () => {
  const { flow, chosen } = aimSetup();
  flow.clickAimCell([9, 9]);
  expect(flow.aim.value.at).toBeNull();
  expect(chosen).toEqual([]);
});

it('clickAimCell_pins_then_a_second_click_sends_the_aim', () => {
  const { flow, chosen } = aimSetup();
  flow.clickAimCell([2, 0]);
  expect(flow.aim.value.at).toEqual([2, 0]);
  expect(chosen).toEqual([]);
  flow.clickAimCell([2, 0]);
  expect(chosen).toEqual([{ type: 'aim', at: [2, 0], sculpt: [] }]);
});

it('confirm_sends_an_aim_choice_with_the_sculpt_list', () => {
  const { flow, chosen } = aimSetup();
  flow.confirm();
  expect(chosen).toEqual([]);
  flow.clickAimCell([3, 0]);
  flow.toggleSculpt('wolf_2');
  flow.confirm();
  expect(chosen).toEqual([{ type: 'aim', at: [3, 0], sculpt: ['wolf_2'] }]);
});

it('toggleSculpt_stops_at_sculpt_max', () => {
  const { flow } = aimSetup();
  flow.toggleSculpt('a');
  flow.toggleSculpt('b');
  flow.toggleSculpt('c');
  expect(flow.aim.value.sculpt).toEqual(['a', 'b']);
  flow.toggleSculpt('a');
  expect(flow.aim.value.sculpt).toEqual(['b']);
});

it('escape_in_aim_sends_cancel', () => {
  const { flow, chosen } = aimSetup();
  flow.escape();
  expect(chosen).toEqual([{ type: 'cancel', cost: 'action' }]);
});

it('the_aim_step_reads_back_as_cancel_in_the_tray', () => {
  const { flow } = aimSetup();
  expect(flow.mode.value).toBe('aim');
  expect(flow.tray.value?.backLabel).toBe('Cancel');
  expect(flow.casting.value).toMatchObject({ name: 'Shatter', slot: 2 });
});

const ACCEPTED_VIEW = { ...VIEW, pending: null } as PartyView;

it('the_outline_starts_when_the_server_accepts_the_aim_and_then_fades', async () => {
  vi.useFakeTimers();
  const { flow, view } = aimSetup();
  flow.clickAimCell([2, 0]);
  flow.clickAimCell([2, 0]);
  await nextTick();
  expect(flow.afterCast.value).toEqual([]);
  view.value = { ...ACCEPTED_VIEW };
  await nextTick();
  expect(flow.afterCast.value).toEqual([[2, 0]]);
  vi.advanceTimersByTime(AFTER_CAST_MS);
  expect(flow.afterCast.value).toEqual([]);
  vi.useRealTimers();
});

it.each([
  [
    'an_error_arrives',
    (parts: ReturnType<typeof aimSetup>) => {
      parts.lastError.value = { code: 'illegal_choice' };
    }
  ],
  [
    'the_prompt_changes',
    (parts: ReturnType<typeof aimSetup>) => {
      parts.promptId.value = 2;
    }
  ]
])('no_outline_when_%s_before_the_server_accepts', async (_name, disturb) => {
  vi.useFakeTimers();
  const parts = aimSetup();
  parts.flow.clickAimCell([2, 0]);
  parts.flow.clickAimCell([2, 0]);
  disturb(parts);
  await nextTick();
  parts.view.value = { ...ACCEPTED_VIEW };
  await nextTick();
  expect(parts.flow.afterCast.value).toEqual([]);
  vi.useRealTimers();
});

it('a_confirm_that_was_not_sent_keeps_the_aim_and_shows_no_outline', async () => {
  const { flow, view, socket } = aimSetup();
  socket.open = false;
  flow.clickAimCell([2, 0]);
  flow.clickAimCell([2, 0]);
  expect(flow.aim.value.at).toEqual([2, 0]);
  view.value = { ...ACCEPTED_VIEW };
  await nextTick();
  expect(flow.afterCast.value).toEqual([]);
});

it('a_cancel_that_was_not_sent_keeps_the_aim', () => {
  const { flow, socket } = aimSetup();
  flow.clickAimCell([2, 0]);
  socket.open = false;
  flow.back();
  expect(flow.aim.value.at).toEqual([2, 0]);
});

it('send_keeps_the_intent_when_the_choice_was_not_sent', () => {
  const { flow, chips, socket, choose } = setup();
  socket.open = false;
  flow.begin(chips().find((chip) => chip.label === 'Magic Missile')!);
  flow.clickFoe('wolf_1');
  flow.clickFoe('wolf_1');
  flow.clickFoe('wolf_1');
  flow.confirm();
  expect(choose).toHaveBeenCalled();
  expect(flow.state.value).not.toBeNull();
});

it('moving_the_pin_drops_sculpt_picks_outside_the_new_area', () => {
  const { flow } = aimSetup();
  flow.clickAimCell([3, 0]);
  flow.toggleSculpt('wolf_2');
  expect(flow.aim.value.sculpt).toEqual(['wolf_2']);
  flow.clickAimCell([2, 0]);
  expect(flow.aim.value.sculpt).toEqual([]);
});

it('confirm_sends_only_sculpt_picks_inside_the_pinned_area', () => {
  const { flow, chosen } = aimSetup();
  flow.clickAimCell([3, 0]);
  flow.aim.value = { at: [3, 0], sculpt: ['wolf_2', 'wolf_1'] };
  flow.confirm();
  expect(chosen).toEqual([{ type: 'aim', at: [3, 0], sculpt: ['wolf_2'] }]);
});

const ATTACK_OPTION = {
  type: 'attack',
  cost: 'action',
  label: 'Attack with Quarterstaff',
  attack: 'quarterstaff',
  targets: ['wolf_1'],
  modes: {}
};

function attackProfile(overrides: object): object {
  return {
    id: 'quarterstaff',
    name: 'Quarterstaff',
    kind: 'melee',
    reach_ft: 5,
    normal_range_ft: null,
    long_range_ft: null,
    to_hit: 4,
    damage: '1d6',
    damage_type: 'bludgeoning',
    ...overrides
  };
}

function reasonSetup(option: object, attacks: object[]) {
  const pendingValue = turn(option);
  const view = ref<PartyView | null>({
    ...VIEW,
    pending: pendingValue,
    creatures: VIEW.creatures.map((creature) =>
      creature.id === 'wren'
        ? {
            ...creature,
            details: { attacks } as unknown as typeof creature.details
          }
        : creature
    )
  });
  const pending = ref<PendingChoice | null>(pendingValue);
  const flow = useCastFlow({
    view,
    pending,
    promptId: ref<number | null>(1),
    nameOf: ref((id: string) => id),
    choose: vi.fn()
  });
  flow.begin(buildChips(pendingValue, (id) => id, false)[0]);
  return flow;
}

it('reasonFor_says_no_line_of_sight_for_a_foe_in_range_that_is_not_a_target', () => {
  const flow = reasonSetup(castOption({ targets: ['wolf_1'] }), []);
  expect(flow.reasonFor([3, 0])).toBe('No line of sight');
});

it.each([
  [{ reach_ft: 5 }, 'Out of reach: 15 ft of 5'],
  [
    { kind: 'ranged', reach_ft: null, normal_range_ft: 20, long_range_ft: 10 },
    'Out of range: 15 ft of 10'
  ],
  [
    { kind: 'ranged', reach_ft: null, normal_range_ft: 20, long_range_ft: 60 },
    'No line of sight'
  ]
])('reasonFor_names_the_reach_or_range_of_an_attack_%#', (profile, reason) => {
  const flow = reasonSetup(ATTACK_OPTION, [attackProfile(profile)]);
  expect(flow.reasonFor([3, 0])).toBe(reason);
});

it.each([
  ['area', 'Shatter'],
  ['cell', 'Misty Step']
])('reasonFor_is_silent_at_the_slot_step_of_a_%s_spell', (target, name) => {
  const flow = reasonSetup(
    castOption({ target, name, targets: [], slots: [2, 3], level: 2 }),
    []
  );
  expect(flow.state.value?.slot).toBeNull();
  expect(flow.reasonFor([2, 0])).toBeNull();
});

const PARTY_VIEW = makeView({
  party: 'heroes',
  active_actor: 'wren',
  creatures: [
    makeCreature({ id: 'wren', name: 'Wren', position: [0, 0] }),
    makeCreature({ id: 'aria', name: 'Aria', position: [2, 0] }),
    makeCreature({ id: 'bram', name: 'Bram', position: [9, 0] }),
    makeFoe({ id: 'wolf_1', name: 'Wolf 1', position: [3, 0] })
  ]
});

function partySetup(
  option: object,
  creatures: PartyView['creatures'] = PARTY_VIEW.creatures
) {
  const pendingValue = turn(option);
  const pending = ref<PendingChoice | null>(pendingValue);
  const view = ref<PartyView | null>({
    ...PARTY_VIEW,
    creatures,
    pending: pendingValue
  });
  const chosen: Choice[] = [];
  const flow = useCastFlow({
    view,
    pending,
    promptId: ref<number | null>(1),
    nameOf: ref((id: string) => id),
    choose: vi.fn((choice: Choice) => {
      chosen.push(choice);
      return true;
    })
  });
  flow.begin(buildChips(pendingValue, (id) => id, false)[0]);
  return { flow, chosen, pending };
}

const CURE_WOUNDS = castOption({
  spell: 'cure_wounds',
  name: 'Cure Wounds',
  target: 'creature',
  effect: 'heal',
  side: 'ally',
  range_ft: 5,
  count: {},
  targets: ['wren', 'aria']
});

it('reticleTargets_include_allies_and_the_caster_marked_friendly', () => {
  const { flow } = partySetup(CURE_WOUNDS);
  expect(
    flow.reticleTargets.value.map((target) => [target.id, target.friendly])
  ).toEqual([
    ['wren', true],
    ['aria', true]
  ]);
});

it('reasonFor_names_the_range_for_an_ally_a_heal_cannot_reach', () => {
  const { flow } = partySetup(CURE_WOUNDS);
  expect(flow.reasonFor([9, 0])).toBe('Out of range: 45 ft of 5');
  expect(flow.reasonFor([3, 0])).toBeNull();
});

it('a_cure_spell_waits_for_a_condition_when_the_target_bears_several', () => {
  const { flow, chosen } = partySetup(
    castOption({
      spell: 'lesser_restoration',
      name: 'Lesser Restoration',
      target: 'creature',
      effect: 'cure',
      level: 2,
      slots: [2],
      count: {},
      targets: ['aria'],
      cures: { aria: ['blinded', 'poisoned'] },
      cure_conditions: ['blinded', 'poisoned']
    })
  );
  flow.confirm();
  expect(chosen).toEqual([]);
  expect(flow.tray.value?.conditions?.map((item) => item.label)).toEqual([
    'Blinded',
    'Poisoned'
  ]);
  flow.pickCondition('poisoned');
  flow.confirm();
  expect(chosen).toEqual([
    {
      type: 'cast',
      spell: 'lesser_restoration',
      slot: 2,
      targets: ['aria'],
      condition: 'poisoned'
    }
  ]);
});

const HOLD_PERSON = castOption({
  spell: 'hold_person',
  name: 'Hold Person',
  level: 2,
  slots: [2],
  effect: 'control',
  distinct: true,
  creature_types: ['humanoid'],
  count: { 2: 1 },
  targets: ['bandit'],
  range_ft: 60
});
const LESSER_RESTORATION = castOption({
  spell: 'lesser_restoration',
  name: 'Lesser Restoration',
  target: 'creature',
  effect: 'cure',
  side: 'ally',
  level: 2,
  slots: [2],
  count: {},
  range_ft: 5,
  targets: ['wren'],
  cures: { wren: ['poisoned'] },
  cure_conditions: ['poisoned', 'paralyzed']
});

it('reasonFor_names_the_creature_type_for_a_foe_in_range_that_is_not_humanoid', () => {
  const { flow } = partySetup(HOLD_PERSON);
  expect(flow.reasonFor([3, 0])).toBe('Not a valid target');
});

it.each([
  [['poisoned'], 'No line of sight'],
  [['prone'], 'Nothing to cure']
])(
  'reasonFor_a_cure_target_in_range_bearing_%j_says_%s',
  (conditions, reason) => {
    const { flow } = partySetup(LESSER_RESTORATION, [
      PARTY_VIEW.creatures[0]!,
      makeCreature({ id: 'aria', position: [1, 0], conditions })
    ]);
    expect(flow.reasonFor([1, 0])).toBe(reason);
  }
);

it('a_new_prompt_does_not_preselect_a_target_for_a_creatures_spell_with_one_target', () => {
  const { flow, pending } = partySetup(HOLD_PERSON);
  expect(flow.state.value?.targets).toEqual([]);
  pending.value = turn(HOLD_PERSON);
  expect(flow.state.value?.targets).toEqual([]);
});

it('back_drops_the_picked_condition_with_the_slot', () => {
  const { flow } = partySetup(
    castOption({
      spell: 'lesser_restoration',
      target: 'creature',
      effect: 'cure',
      level: 2,
      slots: [2, 3],
      count: {},
      targets: ['aria'],
      cures: { aria: ['blinded', 'poisoned'] },
      cure_conditions: ['blinded', 'poisoned']
    })
  );
  flow.pickSlot(2);
  flow.pickCondition('blinded');
  flow.back();
  expect(flow.state.value?.condition).toBeNull();
  expect(flow.state.value?.slot).toBeNull();
});

it.each([
  ['ally', [9, 0], 'Out of range: 45 ft of 5'],
  ['ally', [3, 0], null],
  ['enemy', [9, 0], null],
  ['any', [9, 0], 'Out of range: 45 ft of 5'],
  ['any', [3, 0], 'Out of range: 15 ft of 5']
])('reasonFor_a_%s_spell_at_%j_says_%s', (side, cell, reason) => {
  const { flow } = partySetup({ ...CURE_WOUNDS, side, targets: ['wren'] });
  expect(flow.reasonFor(cell as [number, number])).toBe(reason);
});

it('reasonFor_an_any_side_spell_in_range_says_no_line_of_sight_for_a_foe', () => {
  const { flow } = partySetup({
    ...CURE_WOUNDS,
    side: 'any',
    range_ft: 60,
    targets: ['wren']
  });
  expect(flow.reasonFor([3, 0])).toBe('No line of sight');
});
