import type {
  AttackOption,
  CastOption,
  Choice,
  PendingChoice,
  UseOption
} from '../protocol/protocol';
import { simpleChoice } from '../services/choices';
import { STRINGS } from '../strings';

export type Intent =
  | { kind: 'attack'; option: AttackOption }
  | { kind: 'use'; option: UseOption }
  | { kind: 'cast'; option: CastOption };

export interface Chip {
  key: number | null;
  label: string;
  cost: string;
  mode: 'advantage' | 'disadvantage' | null;
  group: 'action' | 'spell' | 'other';
  /** The level tag of a spell chip: cantrip, 1st, 2nd, and so on. */
  tag: string | null;
  /** A choice to send at once, or null when the chip starts an intent. */
  choice: Choice | null;
  intent: Intent | null;
}

const MAX_KEYED_CHIPS = 9;
const GROUP_ORDER: Chip['group'][] = ['action', 'spell', 'other'];
const ORDINAL_TAGS = ['cantrip', '1st', '2nd', '3rd'];
const OTHER_SIMPLE_TYPES = new Set(['decline', 'cancel']);

type Option = PendingChoice['options'][number];
type ChipDraft = Omit<Chip, 'key'>;

function levelTag(level: number): string {
  return ORDINAL_TAGS[level] ?? `${level}th`;
}

/** The server labels an attack "Attack with X"; the chip and the tray name the weapon only. */
export function attackName(label: string): string {
  return label.startsWith(STRINGS.chips.attackPrefix)
    ? label.slice(STRINGS.chips.attackPrefix.length)
    : label;
}

function costWords(cost: string): string {
  return cost === 'action' ? '' : cost.replace(/_/g, ' ');
}

function draftsFromOption(option: Option): ChipDraft[] {
  switch (option.type) {
    case 'move':
    case 'end_turn':
    case 'aim':
    case 'summon_move': // commanding a summon has no UI yet
    case 'summon_attack':
      return [];
    case 'attack':
      return option.targets.length === 0
        ? []
        : [
            {
              label: attackName(option.label),
              cost: costWords(option.cost),
              mode: null,
              group: 'action',
              tag: null,
              choice: null,
              intent: { kind: 'attack', option }
            }
          ];
    case 'use':
      return option.targets.length === 0
        ? []
        : [
            {
              label: option.label,
              cost: costWords(option.cost),
              mode: null,
              group: 'action',
              tag: null,
              choice: null,
              intent: { kind: 'use', option }
            }
          ];
    case 'cast':
      return [
        {
          label: option.name || option.label,
          cost: costWords(option.cost),
          mode: null,
          group: 'spell',
          tag: levelTag(option.level),
          choice: null,
          intent: { kind: 'cast', option }
        }
      ];
    case 'opportunity_attack':
      return [
        {
          label: option.label,
          cost: costWords(option.cost),
          mode: null,
          group: 'other',
          tag: null,
          choice: {
            type: 'opportunity_attack',
            attack: option.attack,
            target: option.target
          },
          intent: null
        }
      ];
    default:
      return [
        {
          label: option.label,
          cost: costWords(option.cost),
          mode: null,
          group: OTHER_SIMPLE_TYPES.has(option.type) ? 'other' : 'action',
          tag: null,
          choice: simpleChoice(option),
          intent: null
        }
      ];
  }
}

/** One chip per usable option: actions first, then spells, then the rest. Moves go through the map; ending the turn has its own button. */
export function buildChips(
  pending: PendingChoice | null,
  _nameOf: (id: string) => string,
  outcomeOver: boolean
): Chip[] {
  if (pending === null || outcomeOver) {
    return [];
  }
  const drafts = pending.options.flatMap((option) => draftsFromOption(option));
  return GROUP_ORDER.flatMap((group) =>
    drafts.filter((draft) => draft.group === group)
  ).map((draft, index) => ({
    ...draft,
    key: index < MAX_KEYED_CHIPS ? index + 1 : null
  }));
}

/** Direct choices per foe (attack and use), labelled with the option only. The foe popover lists them. */
export function foeChoiceChips(
  pending: PendingChoice | null
): Map<string, Chip[]> {
  const byFoe = new Map<string, Chip[]>();
  if (pending === null) {
    return byFoe;
  }
  const add = (target: string, chip: Chip): void => {
    byFoe.set(target, [...(byFoe.get(target) ?? []), chip]);
  };
  for (const option of pending.options) {
    if (option.type === 'attack') {
      for (const target of option.targets) {
        add(target, {
          key: null,
          label: attackName(option.label),
          cost: costWords(option.cost),
          mode: option.modes[target] ?? null,
          group: 'action',
          tag: null,
          choice: {
            type: 'attack',
            attack: option.attack,
            target,
            bonus: option.cost === 'bonus_action',
            reckless: false
          },
          intent: null
        });
      }
    } else if (option.type === 'use') {
      for (const target of option.targets) {
        add(target, {
          key: null,
          label: option.label,
          cost: costWords(option.cost),
          mode: null,
          group: 'action',
          tag: null,
          choice: { type: 'use', action: option.action, target },
          intent: null
        });
      }
    }
  }
  return byFoe;
}

export function endTurnChoice(pending: PendingChoice | null): Choice | null {
  const hasEndTurn = pending?.options.some(
    (option) => option.type === 'end_turn'
  );
  return hasEndTurn ? { type: 'end_turn', bonus: false } : null;
}

/** True when the open turn offers commands for a summon, which this client cannot send yet. */
export function offersSummonCommands(pending: PendingChoice | null): boolean {
  return (
    pending?.kind === 'turn' &&
    pending.options.some(
      (option) =>
        option.type === 'summon_move' || option.type === 'summon_attack'
    )
  );
}
