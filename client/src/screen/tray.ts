import { isLegalAim } from '../map/aim';
import type {
  AimOption,
  Cell,
  CastOption,
  PartyView
} from '../protocol/protocol';
import { STRINGS } from '../strings';
import { attackName } from './chips';
import { humanize } from './creatures';
import {
  conditionChoices,
  confirmText,
  currentStep,
  isDistinct,
  selectedCondition,
  slotChoices,
  stepTags,
  targetCount,
  type IntentState,
  type StepName
} from './intent';

export type StepStatus = 'done' | 'current' | 'later';

export interface TrayModel {
  title: string;
  steps: { name: string; status: StepStatus }[];
  facts: string[];
  slots:
    | {
        level: number;
        title: string;
        sub: string;
        usable: boolean;
        selected: boolean;
      }[]
    | null;
  picks: { id: string; label: string }[];
  /** The conditions to choose from when the picked target bears several; null otherwise. */
  conditions: { id: string; label: string; selected: boolean }[] | null;
  confirm: { label: string; enabled: boolean };
  backLabel: 'Back' | 'Cancel';
  sculpt: { used: number; max: number } | null;
}

function spellFacts(option: CastOption, slot: number | null): string[] {
  const facts = [
    option.level === 0
      ? STRINGS.tray.facts.cantrip
      : STRINGS.tray.facts.level(slot ?? option.level)
  ];
  if (option.shape !== null && option.size_ft !== null) {
    facts.push(STRINGS.tray.facts.area(option.size_ft, option.shape));
  }
  if (option.damage !== null) {
    facts.push(option.damage);
  }
  return facts;
}

function conditionModel(state: IntentState): TrayModel['conditions'] {
  const choices = conditionChoices(state);
  if (choices === null || choices.length < 2) {
    return null;
  }
  const selected = selectedCondition(state);
  return choices.map((id) => ({
    id,
    label: humanize(id),
    selected: id === selected
  }));
}

function stepLabel(
  name: StepName,
  state: IntentState,
  nameOf: (id: string) => string
): string {
  const { intent } = state;
  const strings = STRINGS.tray.steps;
  switch (name) {
    case 'slot':
      return state.slot === null ? strings.slot : strings.level(state.slot);
    case 'targets': {
      const count = targetCount(state);
      if (
        count === null &&
        intent.kind === 'cast' &&
        intent.option.target === 'creatures'
      ) {
        return strings.targets;
      }
      if (count !== null && count > 1 && isDistinct(state)) {
        return strings.targetsUpTo(state.targets.length, count);
      }
      if (count !== null && count > 1) {
        return strings.targetsOf(state.targets.length, count);
      }
      const first = state.targets[0];
      return first === undefined
        ? strings.target
        : strings.targetOf(nameOf(first));
    }
    case 'aim':
      return strings.aim;
    case 'confirm':
      return intent.kind === 'attack'
        ? strings.attack
        : intent.kind === 'use'
          ? intent.option.label
          : strings.cast;
  }
}

function confirmLabel(
  state: IntentState,
  nameOf: (id: string) => string
): string {
  const { intent } = state;
  const { choice, missing } = confirmText(state);
  if (choice !== null) {
    if (intent.kind === 'attack') {
      return STRINGS.tray.attack(nameOf(state.targets[0]!));
    }
    return intent.kind === 'use'
      ? intent.option.label
      : STRINGS.tray.cast(intent.option.name || intent.option.label);
  }
  if (missing > 0) {
    if (isDistinct(state)) {
      return STRINGS.tray.pickUpTo(targetCount(state) ?? 1);
    }
    return intent.kind === 'cast' && intent.option.target === 'creatures'
      ? STRINGS.tray.pickMore(missing)
      : STRINGS.tray.pickTarget;
  }
  if (conditionChoices(state) !== null && selectedCondition(state) === null) {
    return STRINGS.tray.pickCondition;
  }
  return STRINGS.tray.pickSlot;
}

/** What the tray shows while the player builds an attack, a use or a cast on the client. */
export function trayForIntent(
  state: IntentState,
  view: PartyView,
  nameOf: (id: string) => string
): TrayModel {
  const { intent } = state;
  const actorId = view.pending?.actor ?? view.active_actor;
  const resources =
    view.creatures.find((creature) => creature.id === actorId)?.details
      ?.resources ?? {};
  const onSlotStep = currentStep(state) === 'slot';
  const title =
    intent.kind === 'cast'
      ? intent.option.name || intent.option.label
      : intent.kind === 'attack'
        ? attackName(intent.option.label)
        : intent.option.label;
  return {
    title,
    steps: stepTags(state).map((tag) => ({
      name: stepLabel(tag.name, state, nameOf),
      status: tag.status
    })),
    facts: intent.kind === 'cast' ? spellFacts(intent.option, state.slot) : [],
    slots: onSlotStep
      ? slotChoices(state, resources).map((choice) => ({
          level: choice.level,
          title: STRINGS.tray.slot.level(choice.level),
          sub: !choice.usable
            ? STRINGS.tray.slot.none
            : choice.darts !== null && isDistinct(state)
              ? STRINGS.tray.slot.targets(choice.darts, choice.left)
              : choice.darts !== null
                ? STRINGS.tray.slot.darts(choice.darts, choice.left)
                : STRINGS.tray.slot.left(choice.left),
          usable: choice.usable,
          selected: choice.level === state.slot
        }))
      : null,
    picks: state.targets.map((id) => ({ id, label: nameOf(id) })),
    conditions: conditionModel(state),
    confirm: {
      label: confirmLabel(state, nameOf),
      enabled: confirmText(state).choice !== null
    },
    backLabel: STRINGS.tray.back,
    sculpt: null
  };
}

/** What the tray shows at the server's aim step. */
export function trayForAim(
  option: AimOption,
  aim: { at: Cell | null; sculpt: string[] },
  castOption: CastOption | null
): TrayModel {
  const name = option.name;
  const legal = aim.at !== null && isLegalAim(option, aim.at);
  const strings = STRINGS.tray.steps;
  const steps: TrayModel['steps'] = [];
  if (option.slot !== null) {
    steps.push({ name: strings.level(option.slot), status: 'done' });
  }
  steps.push(
    { name: legal ? strings.aimSet : strings.aim, status: 'current' },
    { name: strings.cast, status: 'later' }
  );
  return {
    title: name,
    steps,
    facts: castOption === null ? [] : spellFacts(castOption, option.slot),
    slots: null,
    picks: [],
    conditions: null,
    confirm: {
      label: legal ? STRINGS.tray.cast(name) : STRINGS.tray.aimHint,
      enabled: legal
    },
    backLabel: STRINGS.tray.cancel,
    sculpt:
      option.sculpt_max > 0
        ? { used: aim.sculpt.length, max: option.sculpt_max }
        : null
  };
}
