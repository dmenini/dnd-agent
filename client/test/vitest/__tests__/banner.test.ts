import { expect, it } from 'vitest';
import type {
  CreatureDetails,
  PartyView,
  PendingChoice
} from '../../../src/protocol/protocol';
import { buildBanner } from '../../../src/screen/banner';
import { makeCreature, makeFoe, makeView } from '../factories';

function details(
  budget: Partial<CreatureDetails['budget']> = {}
): CreatureDetails {
  return {
    budget: {
      actions: 1,
      bonus_actions: 1,
      disengaged: false,
      movement_left_ft: 30,
      reaction_available: true,
      ...budget
    }
  } as CreatureDetails;
}

function pendingOf(
  kind: 'turn' | 'reaction',
  ...types: string[]
): PendingChoice {
  return {
    actor: 'aria',
    kind,
    options: types.map((type) => ({ type, cost: 'free', label: type }))
  } as unknown as PendingChoice;
}

function heroTurnView(overrides: Partial<PartyView> = {}): PartyView {
  return makeView({
    active_actor: 'aria',
    round: 3,
    creatures: [makeCreature({ details: details() }), makeFoe()],
    pending: pendingOf('turn', 'dodge', 'end_turn'),
    ...overrides
  });
}

it('buildBanner_shows_a_hero_turn_with_economy', () => {
  const view = heroTurnView({
    creatures: [
      makeCreature({ details: details({ actions: 0, movement_left_ft: 0 }) })
    ]
  });
  expect(buildBanner(view)).toMatchObject({
    tone: 'ember',
    initial: 'A',
    title: 'Aria, your turn',
    subtitle: 'Round 3',
    numberedTitle: false,
    showDots: false,
    canEndTurn: true,
    canStartNewFight: false,
    economy: [
      { label: 'Action', spent: true },
      { label: 'Bonus action', spent: false },
      { label: 'Reaction', spent: false },
      { label: '0 ft', spent: true }
    ]
  });
});

it('buildBanner_marks_titles_with_digits_as_numbered', () => {
  const view = makeView({
    active_actor: 'wolf_1',
    creatures: [makeCreature(), makeFoe()]
  });
  expect(buildBanner(view)).toMatchObject({
    title: 'Wolf 1 is acting',
    numberedTitle: true
  });
});

it('buildBanner_shows_an_npc_turn_with_dots_and_no_end_turn', () => {
  const view = makeView({
    active_actor: 'wolf_1',
    creatures: [makeCreature(), makeFoe()]
  });
  expect(buildBanner(view)).toMatchObject({
    tone: 'foe',
    showDots: true,
    economy: [],
    canEndTurn: false
  });
});

it('buildBanner_shows_a_hero_reaction', () => {
  const view = heroTurnView({ pending: pendingOf('reaction', 'decline') });
  expect(buildBanner(view)).toMatchObject({
    title: 'Aria, your reaction',
    subtitle: 'Choose a reaction or skip',
    economy: [{ label: 'Reaction', spent: false }],
    canEndTurn: false
  });
});

it.each([
  ['victory', 'heroes', 'Victory', 'verd'],
  ['victory', 'wolves', 'Defeat', 'ember'],
  ['disengaged', null, 'The fight breaks off', 'plain']
] as const)(
  'buildBanner_shows_outcome_%s_won_by_%s_as_%s',
  (result, winner, title, tone) => {
    const view = heroTurnView({ outcome: { result, winner, round: 4 } });
    expect(buildBanner(view)).toMatchObject({
      tone,
      reveal: true,
      initial: null,
      title,
      subtitle: 'Round 4',
      economy: [],
      canEndTurn: false,
      canStartNewFight: true
    });
  }
);

it('buildBanner_waits_when_nobody_is_active', () => {
  expect(buildBanner(makeView())).toMatchObject({
    tone: 'plain',
    title: 'Waiting for the table'
  });
});

it('buildBanner_hides_end_turn_when_the_option_is_missing', () => {
  const view = heroTurnView({ pending: pendingOf('turn', 'dodge') });
  expect(buildBanner(view).canEndTurn).toBe(false);
});

it('banner_says_what_is_being_cast', () => {
  const banner = buildBanner(heroTurnView(), {
    name: 'Magic Missile',
    slot: 1,
    cost: 'bonus_action'
  });
  expect(banner.subtitle).toBe('Casting Magic Missile at level 1');
  expect(
    banner.economy.filter((pill) => pill.casting).map((pill) => pill.label)
  ).toEqual(['Bonus action']);
  expect(
    buildBanner(heroTurnView(), {
      name: 'Fire Bolt',
      slot: null,
      cost: 'action'
    }).subtitle
  ).toBe('Casting Fire Bolt');
});
