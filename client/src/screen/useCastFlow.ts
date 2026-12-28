import { computed, onScopeDispose, ref, watch, type Ref } from 'vue';
import { hitCells, isLegalAim } from '../map/aim';
import { resolveAimClick } from '../map/interactionState';
import type {
  AimOption,
  Cell,
  CastOption,
  Choice,
  PartyView,
  PendingChoice
} from '../protocol/protocol';
import { STRINGS } from '../strings';
import type { CastingInfo } from './banner';
import type { Chip, Intent } from './chips';
import {
  addTarget,
  beginIntent,
  confirmText,
  currentStep,
  legalTargetIds,
  needsSlot,
  pickCondition as pickIntentCondition,
  pickSlot as pickIntentSlot,
  pruneTargets,
  removeTarget,
  targetCount,
  type IntentState
} from './intent';
import { isFriendly } from './creatures';
import { trayForAim, trayForIntent, type TrayModel } from './tray';

export interface AimState {
  at: Cell | null;
  sculpt: string[];
}

/** How long the area of a spell stays outlined after the cast. */
export const AFTER_CAST_MS = 1500;

export type CastMode = 'idle' | 'intent' | 'aim';

function freshIntent(
  intent: Intent,
  pending: PendingChoice | null
): Intent | null {
  if (pending === null || pending.kind !== 'turn') {
    return null;
  }
  for (const option of pending.options) {
    if (
      intent.kind === 'attack' &&
      option.type === 'attack' &&
      option.attack === intent.option.attack
    ) {
      return { kind: 'attack', option };
    }
    if (
      intent.kind === 'use' &&
      option.type === 'use' &&
      option.action === intent.option.action
    ) {
      return { kind: 'use', option };
    }
    if (
      intent.kind === 'cast' &&
      option.type === 'cast' &&
      option.spell === intent.option.spell
    ) {
      return { kind: 'cast', option };
    }
  }
  return null;
}

/** The client side of casting and attacking: pick an action, then slot, targets and aim, then confirm. */
export function useCastFlow(input: {
  view: Ref<PartyView | null>;
  pending: Ref<PendingChoice | null>;
  promptId: Ref<number | null>;
  nameOf: Ref<(creatureId: string) => string>;
  /** True when the choice went out; false when it did not (the socket is closed). */
  choose: (choice: Choice) => boolean;
  /** The last server or connection error; a new one rejects the aim that waits for an answer. */
  lastError?: Ref<unknown>;
}) {
  const { view, pending, promptId, nameOf } = input;
  const state = ref<IntentState | null>(null);
  const aim = ref<AimState>({ at: null, sculpt: [] });
  const lastCast = ref<CastOption | null>(null);
  const afterCast = ref<Cell[]>([]);
  let afterCastTimer: ReturnType<typeof setTimeout> | null = null;
  onScopeDispose(() => {
    if (afterCastTimer !== null) {
      clearTimeout(afterCastTimer);
    }
  });

  /** The cells of an aim the server has not answered yet. */
  let awaitedArea: Cell[] | null = null;

  watch(view, () => {
    if (awaitedArea !== null) {
      const cells = awaitedArea;
      awaitedArea = null;
      outlineArea(cells);
    }
  });
  watch(promptId, () => {
    awaitedArea = null;
  });
  if (input.lastError !== undefined) {
    watch(input.lastError, (error) => {
      if (error !== null) {
        awaitedArea = null;
      }
    });
  }

  function outlineArea(cells: Cell[]): void {
    if (afterCastTimer !== null) {
      clearTimeout(afterCastTimer);
    }
    afterCast.value = cells;
    afterCastTimer = setTimeout(() => {
      afterCast.value = [];
      afterCastTimer = null;
    }, AFTER_CAST_MS);
  }

  const aimOption = computed<AimOption | null>(() =>
    view.value?.outcome == null && pending.value?.kind === 'aim'
      ? (pending.value.options.find((option) => option.type === 'aim') ?? null)
      : null
  );
  const mode = computed<CastMode>(() =>
    aimOption.value !== null
      ? 'aim'
      : state.value !== null && view.value?.outcome == null
        ? 'intent'
        : 'idle'
  );

  function actorId(): string {
    return pending.value?.actor ?? view.value?.active_actor ?? '';
  }

  function reset(): void {
    state.value = null;
    aim.value = { at: null, sculpt: [] };
  }

  watch(promptId, reset, { immediate: true });
  watch(
    pending,
    (current) => {
      if (state.value === null || view.value === null) {
        return;
      }
      const fresh = freshIntent(state.value.intent, current);
      if (fresh === null) {
        state.value = null;
        return;
      }
      const nearest = beginIntent(fresh, view.value, actorId()).targets;
      let next = pruneTargets(
        { ...state.value, intent: fresh, preselected: nearest },
        legalTargetIds(fresh)
      );
      if (targetCount(next) === 1 && next.targets.length === 0) {
        next = {
          ...next,
          targets: beginIntent(fresh, view.value, actorId()).targets
        };
      }
      state.value = next;
    },
    { flush: 'sync' }
  );

  const pickCount = computed<number | null>(() =>
    mode.value === 'intent' && state.value !== null
      ? targetCount(state.value)
      : null
  );

  const legalTargets = computed<string[]>(() =>
    mode.value === 'intent' && state.value !== null
      ? legalTargetIds(state.value.intent)
      : []
  );

  /** Legal creatures, allies and the caster included, with the darts picked on each. Cells come from the view. */
  const reticleTargets = computed(() =>
    legalTargets.value.flatMap((id) => {
      const creature = view.value?.creatures.find((item) => item.id === id);
      if (!creature || creature.dead) {
        return [];
      }
      return [
        {
          id,
          cell: creature.position,
          friendly: isFriendly(view.value!, creature),
          count: state.value?.targets.filter((pick) => pick === id).length ?? 0
        }
      ];
    })
  );

  function send(choice: Choice): void {
    if (choice.type === 'cast' && state.value?.intent.kind === 'cast') {
      lastCast.value = state.value.intent.option;
    }
    if (input.choose(choice)) {
      state.value = null;
    }
  }

  function isAimSpell(current: IntentState): boolean {
    return (
      current.intent.kind === 'cast' &&
      (current.intent.option.target === 'area' ||
        current.intent.option.target === 'cell')
    );
  }

  /** An area or cell spell has nothing to pick on the client once the slot is known: the server asks for the aim next. */
  function sendWhenNothingLeftToPick(): void {
    const current = state.value;
    if (
      current !== null &&
      isAimSpell(current) &&
      currentStep(current) !== 'slot'
    ) {
      const { choice } = confirmText(current);
      if (choice !== null) {
        send(choice);
      }
    }
  }

  function beginIntentFrom(intent: Intent): void {
    if (view.value === null) {
      return;
    }
    state.value = beginIntent(intent, view.value, actorId());
    sendWhenNothingLeftToPick();
  }

  function begin(chip: Chip): void {
    if (chip.choice !== null) {
      input.choose(chip.choice);
    } else if (chip.intent !== null) {
      beginIntentFrom(chip.intent);
    }
  }

  function clickFoe(id: string): void {
    if (
      mode.value !== 'intent' ||
      state.value === null ||
      !legalTargets.value.includes(id)
    ) {
      return;
    }
    state.value = addTarget(state.value, id);
  }

  function contextFoe(id: string): void {
    if (mode.value === 'intent' && state.value !== null) {
      state.value = removeTarget(state.value, id);
    }
  }

  function pickCondition(id: string): void {
    if (state.value !== null) {
      state.value = pickIntentCondition(state.value, id);
    }
  }

  function pickSlot(level: number): void {
    if (state.value === null) {
      return;
    }
    state.value = pickIntentSlot(state.value, level);
    sendWhenNothingLeftToPick();
  }

  function clickAimCell(cell: Cell): void {
    const option = aimOption.value;
    if (option === null) {
      return;
    }
    const outcome = resolveAimClick({
      cell,
      legal: isLegalAim(option, cell),
      pinned: aim.value.at
    });
    if (outcome.type === 'pin') {
      aim.value = {
        at: outcome.cell,
        sculpt: sculptInside(option, outcome.cell, aim.value.sculpt)
      };
    } else if (outcome.type === 'confirm') {
      confirm();
    }
  }

  /** Keeps the sculpt picks whose creature stands inside the area of this aim. */
  function sculptInside(option: AimOption, at: Cell, ids: string[]): string[] {
    const area = hitCells(option, at);
    return ids.filter((id) => {
      const position = view.value?.creatures.find(
        (creature) => creature.id === id
      )?.position;
      return (
        position !== undefined &&
        area.some((cell) => cell[0] === position[0] && cell[1] === position[1])
      );
    });
  }

  function toggleSculpt(id: string): void {
    const option = aimOption.value;
    if (option === null) {
      return;
    }
    if (aim.value.sculpt.includes(id)) {
      aim.value = {
        ...aim.value,
        sculpt: aim.value.sculpt.filter((item) => item !== id)
      };
    } else if (aim.value.sculpt.length < option.sculpt_max) {
      aim.value = { ...aim.value, sculpt: [...aim.value.sculpt, id] };
    }
  }

  function confirm(): void {
    const option = aimOption.value;
    if (option !== null) {
      const at = aim.value.at;
      if (at !== null && isLegalAim(option, at)) {
        const sent = input.choose({
          type: 'aim',
          at,
          sculpt: sculptInside(option, at, aim.value.sculpt)
        });
        if (sent) {
          awaitedArea = hitCells(option, at);
          aim.value = { at: null, sculpt: [] };
        }
      }
      return;
    }
    if (state.value === null) {
      return;
    }
    const { choice } = confirmText(state.value);
    if (choice !== null) {
      send(choice);
    }
  }

  /** Back one step. At the aim step it sends the server's cancel. */
  function back(): void {
    if (aimOption.value !== null) {
      if (input.choose({ type: 'cancel', cost: 'action' })) {
        aim.value = { at: null, sculpt: [] };
      }
      return;
    }
    const current = state.value;
    if (current === null) {
      return;
    }
    state.value =
      needsSlot(current) && current.slot !== null
        ? {
            ...current,
            slot: null,
            targets: current.preselected,
            condition: null
          }
        : null;
  }

  const tray = computed<TrayModel | null>(() => {
    if (view.value === null) {
      return null;
    }
    if (aimOption.value !== null) {
      const known =
        lastCast.value?.spell === aimOption.value.spell ? lastCast.value : null;
      return trayForAim(aimOption.value, aim.value, known);
    }
    return state.value === null
      ? null
      : trayForIntent(state.value, view.value, nameOf.value);
  });

  /** The range of the spell at the aim step, when its cast option is still known. */
  const castRangeFeet = computed<number | null>(() =>
    aimOption.value !== null && lastCast.value?.spell === aimOption.value.spell
      ? lastCast.value.range_ft
      : null
  );

  const casting = computed<CastingInfo | undefined>(() => {
    if (aimOption.value !== null) {
      return {
        name: aimOption.value.name,
        slot: aimOption.value.slot,
        cost: aimOption.value.cost
      };
    }
    const intent = state.value?.intent;
    return mode.value === 'intent' && intent?.kind === 'cast'
      ? {
          name: intent.option.name || intent.option.label,
          slot: state.value!.slot,
          cost: intent.option.cost
        }
      : undefined;
  });

  /** Why a foe has no reticle, for the board label; null when there is nothing to say. */
  function reasonFor(cell: Cell): string | null {
    const current = state.value;
    if (mode.value !== 'intent' || current === null || view.value === null) {
      return null;
    }
    const actor = view.value.creatures.find((item) => item.id === actorId());
    const creature = view.value.creatures.find(
      (item) =>
        !item.dead &&
        item.position[0] === cell[0] &&
        item.position[1] === cell[1]
    );
    if (!actor || !creature || legalTargets.value.includes(creature.id)) {
      return null;
    }
    // An attack aims at foes; a spell aims at the side the server names, and a null side has no creature to pick.
    const side =
      current.intent.kind === 'cast' ? current.intent.option.side : 'enemy';
    const friendly = isFriendly(view.value, creature);
    if (
      side === null ||
      (side === 'ally' && !friendly) ||
      (side === 'enemy' && friendly)
    ) {
      return null;
    }
    const feet =
      5 *
      Math.max(
        Math.abs(actor.position[0] - creature.position[0]),
        Math.abs(actor.position[1] - creature.position[1])
      );
    if (current.intent.kind === 'cast') {
      const { range_ft: range, target } = current.intent.option;
      if (target !== 'creature' && target !== 'creatures') {
        return null;
      }
      // The server limits a spell target to range, line of sight, creature type and, for a cure, a condition to remove.
      if (feet > range) {
        return STRINGS.board.outOfRange(feet, range);
      }
      const { creature_types: types, cure_conditions: curable } =
        current.intent.option;
      if (types.length > 0 && !types.includes(creature.creature_type)) {
        return STRINGS.board.wrongCreatureType;
      }
      if (
        curable.length > 0 &&
        !creature.conditions.some((condition) => curable.includes(condition))
      ) {
        return STRINGS.board.nothingToCure;
      }
      return STRINGS.board.noLineOfSight;
    }
    if (current.intent.kind === 'attack') {
      const attackId = current.intent.option.attack;
      const profile = actor.details?.attacks.find(
        (attack) => attack.id === attackId
      );
      if (!profile) {
        return null;
      }
      if (profile.kind === 'melee') {
        return feet > profile.reach_ft
          ? STRINGS.board.outOfReachBy(feet, profile.reach_ft)
          : null;
      }
      if (profile.long_range_ft === null) {
        return null;
      }
      // The server limits a ranged attack to long range and line of sight only.
      return feet > profile.long_range_ft
        ? STRINGS.board.outOfRange(feet, profile.long_range_ft)
        : STRINGS.board.noLineOfSight;
    }
    return null;
  }

  return {
    state,
    mode,
    aim,
    aimOption,
    castRangeFeet,
    tray,
    casting,
    afterCast,
    legalTargets,
    targetCount: pickCount,
    reticleTargets,
    begin,
    beginIntent: beginIntentFrom,
    clickFoe,
    contextFoe,
    pickSlot,
    pickCondition,
    clickAimCell,
    toggleSculpt,
    confirm,
    back,
    escape: back,
    reasonFor
  };
}
