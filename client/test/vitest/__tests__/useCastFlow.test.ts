import { nextTick, ref } from 'vue';
import { expect, it, vi } from 'vitest';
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
  const choose = vi.fn((choice: Choice) => chosen.push(choice));
  const nameOf = ref((id: string) => id);
  const flow = useCastFlow({ view, pending, promptId, nameOf, choose });
  const chips = () => buildChips(pending.value, nameOf.value, false);
  return { flow, view, pending, promptId, chosen, choose, chips };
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
  expect(chosen).toEqual([{ type: 'dodge' }]);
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
      targets: ['wolf_1', 'wolf_1', 'wolf_2']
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
    { type: 'cast', spell: 'shatter', slot: 2, targets: [] }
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
