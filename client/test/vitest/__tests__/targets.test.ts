import { expect, it } from 'vitest';
import type { PendingChoice } from '../../../src/protocol/protocol';
import { buildChips } from '../../../src/screen/chips';
import { foeTargets } from '../../../src/map/targets';
import { makeCreature, makeFoe, makeView } from '../factories';

const nameOf = (id: string) => id;

function pendingWith(options: object[]): PendingChoice {
  return { actor: 'aria', kind: 'turn', options } as unknown as PendingChoice;
}

const ATTACKS = [
  {
    type: 'attack',
    label: 'Longbow',
    cost: 'action',
    attack: 'longbow',
    targets: ['wolf_1', 'wolf_2'],
    modes: {}
  },
  {
    type: 'attack',
    label: 'Shortsword',
    cost: 'action',
    attack: 'shortsword',
    targets: ['wolf_1'],
    modes: {}
  },
  {
    type: 'use',
    label: 'Hunters mark',
    cost: 'bonus_action',
    action: 'mark',
    targets: ['wolf_1', 'bram']
  }
];

const VIEW = makeView({
  creatures: [
    makeCreature({ id: 'aria' }),
    makeCreature({ id: 'bram', name: 'Bram', position: [0, 0] }),
    makeFoe({ id: 'wolf_1', position: [2, 1] }),
    makeFoe({ id: 'wolf_2', name: 'Wolf 2', position: [3, 1], dead: true }),
    makeFoe({ id: 'wolf_3', name: 'Wolf 3', position: [3, 2] })
  ]
});

it('foeTargets lists each targeted foe with its chips in order', () => {
  const chips = buildChips(pendingWith(ATTACKS), nameOf, false);
  const targets = foeTargets(VIEW, chips);
  expect(targets.map((target) => target.id)).toEqual(['wolf_1']);
  expect(targets[0]!.cell).toEqual([2, 1]);
  expect(targets[0]!.chips.map((chip) => chip.choice.type)).toEqual([
    'attack',
    'attack',
    'use'
  ]);
  expect(targets[0]!.chips.map((chip) => chip.label)).toEqual([
    'Longbow · wolf_1',
    'Shortsword · wolf_1',
    'Hunters mark · wolf_1'
  ]);
});

it('foeTargets skips allies, dead foes and untargeted foes', () => {
  const chips = buildChips(pendingWith(ATTACKS), nameOf, false);
  const ids = foeTargets(VIEW, chips).map((target) => target.id);
  expect(ids).not.toContain('bram');
  expect(ids).not.toContain('wolf_2');
  expect(ids).not.toContain('wolf_3');
});

it('foeTargets ignores opportunity attack chips', () => {
  const chips = buildChips(
    pendingWith([
      {
        type: 'opportunity_attack',
        label: 'Strike',
        cost: 'reaction',
        attack: 'sword',
        target: 'wolf_1'
      }
    ]),
    nameOf,
    false
  );
  expect(foeTargets(VIEW, chips)).toEqual([]);
});

it('foeTargets is empty without chips', () => {
  expect(foeTargets(VIEW, [])).toEqual([]);
});
