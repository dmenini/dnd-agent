import { expect, it } from 'vitest';
import type { Chip, Intent } from '../../../src/screen/chips';
import { keyAction } from '../../../src/screen/keys';

const CHIPS: Chip[] = [
  {
    key: 1,
    label: 'Dodge',
    cost: 'action',
    mode: null,
    group: 'action',
    tag: null,
    choice: { type: 'dodge', cost: 'action' },
    intent: null
  },
  {
    key: 2,
    label: 'Dash',
    cost: 'action',
    mode: null,
    group: 'action',
    tag: null,
    choice: { type: 'dash', cost: 'action' },
    intent: null
  }
];
const END_TURN = { type: 'end_turn', cost: 'action' } as const;
const PLAIN = { ctrlKey: false, metaKey: false, altKey: false, typing: false };

it('keyAction_chooses_the_chip_with_that_number', () => {
  expect(keyAction({ key: '2', ...PLAIN }, CHIPS, END_TURN)).toEqual({
    type: 'choose',
    choice: { type: 'dash', cost: 'action' }
  });
});

it.each(['e', 'E'])('keyAction_ends_the_turn_on_%s', (key) => {
  expect(keyAction({ key, ...PLAIN }, CHIPS, END_TURN)).toEqual({
    type: 'choose',
    choice: END_TURN
  });
});

it('keyAction_ignores_e_when_the_turn_cannot_end', () => {
  expect(keyAction({ key: 'e', ...PLAIN }, CHIPS, null)).toBeNull();
});

it.each([
  ['ctrl', { ctrlKey: true }],
  ['meta', { metaKey: true }],
  ['alt', { altKey: true }],
  ['typing', { typing: true }]
])('keyAction_ignores_%s', (_name, override) => {
  expect(
    keyAction({ key: '1', ...PLAIN, ...override }, CHIPS, END_TURN)
  ).toBeNull();
});

it('keyAction_ignores_a_number_with_no_chip', () => {
  expect(keyAction({ key: '7', ...PLAIN }, CHIPS, END_TURN)).toBeNull();
});

it('keyAction_begins_an_intent_for_an_intent_chip', () => {
  const intent: Intent = {
    kind: 'attack',
    option: {
      type: 'attack',
      cost: 'action',
      label: 'Longsword',
      attack: 'longsword',
      targets: ['wolf_1'],
      modes: {},
      reckless: false
    }
  };
  const chips: Chip[] = [
    {
      key: 1,
      label: 'Longsword',
      cost: '',
      mode: null,
      group: 'action',
      tag: null,
      choice: null,
      intent
    }
  ];
  expect(keyAction({ key: '1', ...PLAIN }, chips, END_TURN)).toEqual({
    type: 'begin',
    intent
  });
});

it('keyAction_ignores_number_keys_during_an_intent', () => {
  expect(
    keyAction({ key: '1', ...PLAIN, intentOpen: true }, CHIPS, END_TURN)
  ).toBeNull();
});

it('keyAction_does_not_end_the_turn_while_an_intent_is_open', () => {
  expect(
    keyAction({ key: 'e', ...PLAIN, intentOpen: true }, CHIPS, END_TURN)
  ).toBeNull();
});
