import { expect, it } from 'vitest';
import { buildInitiative } from '../../../src/screen/initiative';
import { makeCreature, makeFoe, makeView } from '../factories';

it('buildInitiative_follows_turn_order_and_marks_the_current_entry', () => {
  const view = makeView({
    active_actor: 'wolf_1',
    turn_order: ['aria', 'wolf_1'],
    creatures: [makeFoe(), makeCreature({ health: 'down' })]
  });
  expect(buildInitiative(view)).toEqual([
    {
      id: 'aria',
      name: 'Aria',
      side: 'hero',
      tone: 'ember',
      label: 'A',
      current: false,
      down: true
    },
    {
      id: 'wolf_1',
      name: 'Wolf 1',
      side: 'foe',
      tone: 'bronze',
      label: 'W1',
      current: true,
      down: false
    }
  ]);
});

it('buildInitiative_skips_ids_missing_from_creatures', () => {
  const view = makeView({
    turn_order: ['aria', 'wolf_9'],
    creatures: [makeCreature()]
  });
  expect(buildInitiative(view).map((entry) => entry.id)).toEqual(['aria']);
});
