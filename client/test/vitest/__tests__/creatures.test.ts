import { expect, it } from 'vitest';
import {
  creatureLabel,
  heroTone,
  humanize,
  nameLookup
} from '../../../src/screen/creatures';
import { makeCreature, makeFoe, makeView } from '../factories';

it('heroTone_assigns_ember_then_verd_by_sorted_id', () => {
  const view = makeView({
    creatures: [
      makeCreature({ id: 'bram', name: 'Bram' }),
      makeCreature({ id: 'aria' })
    ]
  });
  expect(heroTone(view, 'aria')).toBe('ember');
  expect(heroTone(view, 'bram')).toBe('verd');
});

it('heroTone_gives_the_third_hero_mist', () => {
  const view = makeView({
    creatures: [
      makeCreature({ id: 'aria' }),
      makeCreature({ id: 'bram' }),
      makeCreature({ id: 'wren' }),
      makeCreature({ id: 'zed' })
    ]
  });
  expect(heroTone(view, 'wren')).toBe('mist');
  expect(heroTone(view, 'zed')).toBe('bronze');
});

it('heroTone_is_bronze_for_a_fourth_hero_and_for_foes', () => {
  const view = makeView({
    creatures: [
      makeCreature({ id: 'aria' }),
      makeCreature({ id: 'bram' }),
      makeCreature({ id: 'cleo' }),
      makeCreature({ id: 'dara' }),
      makeFoe()
    ]
  });
  expect(heroTone(view, 'dara')).toBe('bronze');
  expect(heroTone(view, 'wolf_1')).toBe('bronze');
});

it.each([
  ['Wolf 2', false, 'W2'],
  ['Bandit 1', false, 'B1'],
  ['wolf 12', false, 'W12'],
  ['Bandit', false, 'B'],
  ['aria', true, 'A']
])('creatureLabel_of_%s_friendly_%s_is_%s', (name, friendly, expected) => {
  expect(creatureLabel(name, friendly)).toBe(expected);
});

it('nameLookup_falls_back_to_the_id', () => {
  const nameOf = nameLookup(makeView({ creatures: [makeCreature()] }));
  expect(nameOf('aria')).toBe('Aria');
  expect(nameOf('ghost_9')).toBe('ghost_9');
});

it.each([
  ['second_wind', 'Second wind'],
  ['bonus_action', 'Bonus action'],
  ['dash', 'Dash']
])('humanize_turns_%s_into_%s', (id, expected) => {
  expect(humanize(id)).toBe(expected);
});

it('nameLookup_knows_creatures_seen_earlier_and_words_the_unknown', () => {
  const view = makeView({
    creatures: [makeCreature()],
    last_seen: [{ cell: [3, 2], creature: 'wolf_2', name: 'Wolf 2', round: 1 }]
  });
  const nameOf = nameLookup(view);
  expect(nameOf('wolf_2')).toBe('Wolf 2');
  expect(nameOf('unknown')).toBe('Someone');
});

it('creatureLabel_tells_foes_of_different_kinds_apart', () => {
  expect(creatureLabel('Wolf 1', false)).not.toBe(
    creatureLabel('Bandit 1', false)
  );
});
