import type { Choice, PendingChoice } from '../protocol/protocol';
import { STRINGS } from '../strings';

export interface Chip {
  key: number | null;
  label: string;
  cost: string;
  mode: 'advantage' | 'disadvantage' | null;
  choice: Choice;
}

const MAX_KEYED_CHIPS = 9;

type Option = PendingChoice['options'][number];
type ChipDraft = Omit<Chip, 'key'>;

function draftsFromOption(
  option: Option,
  nameOf: (id: string) => string
): ChipDraft[] {
  switch (option.type) {
    case 'move':
    case 'end_turn':
      return [];
    case 'attack':
      return option.targets.map((target) => ({
        label: STRINGS.chips.withTarget(option.label, nameOf(target)),
        cost: option.cost,
        mode: option.modes[target] ?? null,
        choice: {
          type: 'attack',
          attack: option.attack,
          target,
          bonus: option.cost === 'bonus_action',
          reckless: false
        }
      }));
    case 'use':
      return option.targets.map((target) => ({
        label: STRINGS.chips.withTarget(option.label, nameOf(target)),
        cost: option.cost,
        mode: null,
        choice: { type: 'use', action: option.action, target }
      }));
    case 'cast':
    case 'aim':
      return [];
    case 'opportunity_attack':
      return [
        {
          label: option.label,
          cost: option.cost,
          mode: null,
          choice: {
            type: 'opportunity_attack',
            attack: option.attack,
            target: option.target
          }
        }
      ];
    default:
      return [
        {
          label: option.label,
          cost: option.cost,
          mode: null,
          choice: { type: option.type }
        }
      ];
  }
}

/** One chip per usable option or target. Moves go through the map; ending the turn has its own button. */
export function buildChips(
  pending: PendingChoice | null,
  nameOf: (id: string) => string,
  outcomeOver: boolean
): Chip[] {
  if (pending === null || outcomeOver) {
    return [];
  }
  return pending.options
    .flatMap((option) => draftsFromOption(option, nameOf))
    .map((draft, index) => ({
      ...draft,
      cost: draft.cost.replace(/_/g, ' '),
      key: index < MAX_KEYED_CHIPS ? index + 1 : null
    }));
}

export function endTurnChoice(pending: PendingChoice | null): Choice | null {
  const hasEndTurn = pending?.options.some(
    (option) => option.type === 'end_turn'
  );
  return hasEndTurn ? { type: 'end_turn' } : null;
}
