import type { Choice, PartyView } from '../protocol/protocol';
import type { Intent } from './chips';

export interface IntentState {
  intent: Intent;
  slot: number | null;
  targets: string[];
  /** The nearest legal target picked when the intent began; a slot change or a step back returns to it. */
  preselected: string[];
  /** The condition a cure spell removes; null until picked. */
  condition: string | null;
}

export type StepName = 'slot' | 'targets' | 'aim' | 'confirm';

export interface SlotChoice {
  level: number;
  left: number;
  usable: boolean;
  darts: number | null;
}

const SLOT_RESOURCE = /^spell_slot_(\d+)$/;

function chebyshev(from: [number, number], to: [number, number]): number {
  return Math.max(Math.abs(from[0] - to[0]), Math.abs(from[1] - to[1]));
}

function isCureOption(intent: Intent): boolean {
  return intent.kind === 'cast' && Object.keys(intent.option.cures).length > 0;
}

export function legalTargetIds(intent: Intent): string[] {
  if (intent.kind === 'cast' && intent.option.target === 'self') {
    return [];
  }
  return intent.kind === 'cast' && isCureOption(intent)
    ? Object.keys(intent.option.cures)
    : intent.option.targets;
}

/** True when the spell count is a maximum and each target can be picked once. */
export function isDistinct(state: IntentState): boolean {
  return (
    state.intent.kind === 'cast' &&
    state.intent.option.target === 'creatures' &&
    state.intent.option.distinct
  );
}

/** The conditions the picked target bears and the spell can remove; null for a spell that cures nothing. */
export function conditionChoices(state: IntentState): string[] | null {
  const { intent } = state;
  if (intent.kind !== 'cast' || !isCureOption(intent)) {
    return null;
  }
  const target = state.targets[0];
  return target === undefined ? [] : (intent.option.cures[target] ?? []);
}

/** The condition to send: the picked one, or the only one the target bears. */
export function selectedCondition(state: IntentState): string | null {
  const choices = conditionChoices(state) ?? [];
  if (state.condition !== null && choices.includes(state.condition)) {
    return state.condition;
  }
  return choices.length === 1 ? choices[0]! : null;
}

export function pickCondition(state: IntentState, id: string): IntentState {
  return { ...state, condition: id };
}

/** The nearest legal target by Chebyshev distance. A tie goes to the first in option order. */
function nearestTarget(
  intent: Intent,
  view: PartyView,
  actorId: string
): string[] {
  const actor = view.creatures.find((creature) => creature.id === actorId);
  if (!actor) {
    return [];
  }
  let best: { id: string; distance: number } | null = null;
  for (const id of legalTargetIds(intent)) {
    const creature = view.creatures.find((candidate) => candidate.id === id);
    if (!creature) {
      continue;
    }
    const distance = chebyshev(actor.position, creature.position);
    if (best === null || distance < best.distance) {
      best = { id, distance };
    }
  }
  return best === null ? [] : [best.id];
}

function picksOneTarget(intent: Intent): boolean {
  return intent.kind !== 'cast' || intent.option.target === 'creature';
}

/** Starts an intent. A cantrip or a single castable level skips the slot step. The nearest legal target is preselected. */
export function beginIntent(
  intent: Intent,
  view: PartyView,
  actorId: string
): IntentState {
  const slot =
    intent.kind === 'cast' && intent.option.slots.length === 1
      ? intent.option.slots[0]!
      : null;
  const preselected = picksOneTarget(intent)
    ? nearestTarget(intent, view, actorId)
    : [];
  return { intent, slot, targets: preselected, preselected, condition: null };
}

/** True when the player must choose between several slot levels. */
export function needsSlot(state: IntentState): boolean {
  return (
    state.intent.kind === 'cast' &&
    state.intent.option.level > 0 &&
    state.intent.option.slots.length > 1
  );
}

/** Every slot level the spell can use, spent ones included but marked unusable. */
export function slotChoices(
  state: IntentState,
  resources: Record<string, number>
): SlotChoice[] {
  if (state.intent.kind !== 'cast') {
    return [];
  }
  const { option } = state.intent;
  const levels = new Set<number>(option.slots);
  for (const name of Object.keys(resources)) {
    const level = Number(SLOT_RESOURCE.exec(name)?.[1]);
    if (level >= option.level && level > 0) {
      levels.add(level);
    }
  }
  return [...levels]
    .sort((left, right) => left - right)
    .map((level) => ({
      level,
      left: resources[`spell_slot_${level}`] ?? 0,
      usable: option.slots.includes(level),
      darts:
        option.target === 'creatures' ? (option.count[level] ?? null) : null
    }));
}

/** How many targets the server needs: 1 for attacks, uses and single-target casts, null when no pick is needed. */
export function targetCount(state: IntentState): number | null {
  const { intent } = state;
  if (intent.kind !== 'cast') {
    return 1;
  }
  const { option } = intent;
  if (option.target === 'creature') {
    return 1;
  }
  if (option.target === 'creatures') {
    return option.count[state.slot ?? 0] ?? null;
  }
  return null;
}

/** How many picks the server needs at least: the count, or 1 when the count is a maximum. */
export function minTargets(state: IntentState): number {
  const count = targetCount(state);
  return count === null ? 0 : isDistinct(state) ? 1 : count;
}

export function pickSlot(state: IntentState, level: number): IntentState {
  const legal = legalTargetIds(state.intent);
  const keepsPicks =
    state.targets.length > 0 && state.targets.every((id) => legal.includes(id));
  return {
    ...state,
    slot: level,
    targets: keepsPicks ? state.targets : state.preselected,
    condition: keepsPicks ? state.condition : null
  };
}

export function addTarget(state: IntentState, id: string): IntentState {
  const count = targetCount(state);
  if (count === null) {
    return state;
  }
  if (isDistinct(state) && state.targets.includes(id)) {
    return {
      ...state,
      targets: state.targets.filter((pick) => pick !== id)
    };
  }
  if (count === 1) {
    return { ...state, targets: [id], condition: null };
  }
  if (state.targets.length >= count) {
    return state;
  }
  return { ...state, targets: [...state.targets, id] };
}

/** Drops one dart of this target. */
export function removeTarget(state: IntentState, id: string): IntentState {
  const index = state.targets.lastIndexOf(id);
  if (index < 0) {
    return state;
  }
  return {
    ...state,
    targets: state.targets.filter((_, position) => position !== index)
  };
}

/** Drops picks that are no longer legal, for example a foe that died or left sight between two prompts. */
export function pruneTargets(state: IntentState, legal: string[]): IntentState {
  const kept = state.targets.filter((id) => legal.includes(id));
  return kept.length === state.targets.length
    ? state
    : { ...state, targets: kept };
}

function isAimSpell(state: IntentState): boolean {
  return (
    state.intent.kind === 'cast' &&
    (state.intent.option.target === 'area' ||
      state.intent.option.target === 'cell')
  );
}

function stepNames(state: IntentState): StepName[] {
  const names: StepName[] = [];
  if (needsSlot(state)) {
    names.push('slot');
  }
  if (isAimSpell(state)) {
    names.push('aim');
  } else if (
    state.intent.kind !== 'cast' ||
    state.intent.option.target === 'creature' ||
    state.intent.option.target === 'creatures'
  ) {
    names.push('targets');
  }
  names.push('confirm');
  return names;
}

export function currentStep(state: IntentState): StepName {
  const names = stepNames(state);
  if (needsSlot(state) && state.slot === null) {
    return 'slot';
  }
  return names.find((name) => name !== 'slot') ?? 'confirm';
}

export function stepTags(
  state: IntentState
): { name: StepName; status: 'done' | 'current' | 'later' }[] {
  const names = stepNames(state);
  const current = names.indexOf(currentStep(state));
  return names.map((name, index) => ({
    name,
    status: index < current ? 'done' : index === current ? 'current' : 'later'
  }));
}

/** The choice to send, or null while picks are missing. `missing` counts the darts still needed. */
export function confirmText(state: IntentState): {
  choice: Choice | null;
  missing: number;
} {
  const { intent } = state;
  const count = targetCount(state);
  const missing = Math.max(0, minTargets(state) - state.targets.length);
  if (missing > 0) {
    return { choice: null, missing };
  }
  switch (intent.kind) {
    case 'attack':
      return {
        choice: {
          type: 'attack',
          attack: intent.option.attack,
          target: state.targets[0]!
        },
        missing: 0
      };
    case 'use':
      return {
        choice: {
          type: 'use',
          action: intent.option.action,
          target: state.targets[0]!
        },
        missing: 0
      };
    case 'cast': {
      if (intent.option.level > 0 && state.slot === null) {
        return { choice: null, missing: 0 };
      }
      const condition =
        conditionChoices(state) === null ? null : selectedCondition(state);
      if (conditionChoices(state) !== null && condition === null) {
        return { choice: null, missing: 0 };
      }
      const picks = count === null ? [] : state.targets;
      return {
        choice: {
          type: 'cast',
          spell: intent.option.spell,
          slot: intent.option.level > 0 ? state.slot : null,
          targets: picks,
          condition
        },
        missing: 0
      };
    }
  }
}
