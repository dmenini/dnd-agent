import { expect, it } from 'vitest';
import type { Choice } from '../../../src/protocol/protocol';
import { choiceFromOption, type Option } from '../../../src/services/choices';

const CASES: [string, Option, Choice | null][] = [
  [
    'simple',
    { type: 'dash', cost: 'action', label: 'Dash' } as Option,
    { type: 'dash', cost: 'action' } as Choice
  ],
  [
    'attack',
    {
      type: 'attack',
      cost: 'action',
      label: 'Sword',
      attack: 'longsword',
      targets: ['orc_1', 'orc_2'],
      modes: {}
    } as Option,
    {
      type: 'attack',
      attack: 'longsword',
      target: 'orc_1',
      bonus: false,
      reckless: false
    } as Choice
  ],
  [
    'use',
    {
      type: 'use',
      cost: 'action',
      label: 'Heal',
      action: 'cure_wounds',
      targets: ['hero']
    } as Option,
    { type: 'use', action: 'cure_wounds', target: 'hero' } as Choice
  ],
  [
    'opportunity attack',
    {
      type: 'opportunity_attack',
      cost: 'reaction',
      label: 'Strike',
      attack: 'longsword',
      target: 'orc_1'
    } as Option,
    {
      type: 'opportunity_attack',
      attack: 'longsword',
      target: 'orc_1'
    } as Choice
  ],
  [
    'move',
    {
      type: 'move',
      cost: 'movement',
      label: 'Move',
      reachable: { '2,3': 5, '3,3': 10 },
      tactics: {}
    } as Option,
    { type: 'move', to: [2, 3], via: [] } as Choice
  ],
  [
    'move without reachable cells',
    {
      type: 'move',
      cost: 'movement',
      label: 'Move',
      reachable: {},
      tactics: {}
    } as Option,
    null
  ],
  [
    'attack without targets',
    {
      type: 'attack',
      cost: 'action',
      label: 'Sword',
      attack: 'longsword',
      targets: [],
      modes: {},
      reckless: false
    } as Option,
    null
  ]
];

it.each(CASES)(
  'builds a choice from a %s option',
  (_name, option, expected) => {
    expect(choiceFromOption(option)).toEqual(expected);
  }
);
