import type { Choice, Options, SimpleOption } from '../protocol/protocol';

export type Option = Options[number];

/** The choice for a simple option. Only a bonus-action option is paid for with the bonus action. */
export function simpleChoice(
  option: Pick<SimpleOption, 'type' | 'cost'>
): Choice {
  return {
    type: option.type,
    bonus: option.cost === 'bonus_action'
  };
}

function parseCell(key: string): [number, number] | null {
  const [column, row] = key.split(',').map(Number);
  if (column === undefined || row === undefined) {
    return null;
  }
  if (!Number.isInteger(column) || !Number.isInteger(row)) {
    return null;
  }
  return [column, row];
}

/**
 * Builds a choice from an option for the debug page: it picks the first legal
 * target or cell. Returns null when the option has nothing legal to pick.
 */
export function choiceFromOption(option: Option): Choice | null {
  switch (option.type) {
    case 'move': {
      const firstKey = Object.keys(option.reachable)[0];
      const cell = firstKey === undefined ? null : parseCell(firstKey);
      return cell === null ? null : { type: 'move', to: cell, via: [] };
    }
    case 'attack': {
      const target = option.targets[0];
      return target === undefined
        ? null
        : {
            type: 'attack',
            attack: option.attack,
            target,
            bonus: option.cost === 'bonus_action',
            reckless: false
          };
    }
    case 'use': {
      const target = option.targets[0];
      return target === undefined
        ? null
        : { type: 'use', action: option.action, target };
    }
    case 'cast':
    case 'aim':
    case 'summon_move':
    case 'summon_attack':
      return null;
    case 'opportunity_attack':
      return {
        type: 'opportunity_attack',
        attack: option.attack,
        target: option.target
      };
    default:
      return simpleChoice(option);
  }
}
