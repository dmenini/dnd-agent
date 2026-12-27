import type { CreatureView, PartyView } from '../protocol/protocol';
import { endTurnChoice } from './chips';
import { creatureLabel, heroTone, isFriendly, type Tone } from './creatures';

export interface EconomyPill {
  label: string;
  spent: boolean;
}

export interface BannerModel {
  tone: Tone | 'foe' | 'plain';
  initial: string | null;
  title: string;
  numberedTitle: boolean;
  subtitle: string;
  economy: EconomyPill[];
  showDots: boolean;
  canEndTurn: boolean;
  canStartNewFight: boolean;
}

function banner(
  tone: BannerModel['tone'],
  initial: string | null,
  title: string,
  subtitle: string,
  rest: Partial<BannerModel> = {}
): BannerModel {
  return {
    tone,
    initial,
    title,
    numberedTitle: /\d/.test(title),
    subtitle,
    economy: [],
    showDots: false,
    canEndTurn: false,
    canStartNewFight: false,
    ...rest
  };
}

function outcomeBanner(view: PartyView): BannerModel {
  const outcome = view.outcome!;
  const title =
    outcome.result === 'disengaged'
      ? 'The fight breaks off'
      : outcome.winner === view.party
        ? 'Victory'
        : 'Defeat';
  return banner('plain', null, title, `Round ${outcome.round}`, {
    canStartNewFight: true
  });
}

function economyOf(actor: CreatureView): EconomyPill[] {
  const budget = actor.details?.budget;
  if (!budget) {
    return [];
  }
  return [
    { label: 'Action', spent: budget.actions === 0 },
    { label: 'Bonus action', spent: budget.bonus_actions === 0 },
    { label: 'Reaction', spent: !budget.reaction_available },
    {
      label: `${budget.movement_left_ft} ft`,
      spent: budget.movement_left_ft === 0
    }
  ];
}

export function buildBanner(view: PartyView): BannerModel {
  if (view.outcome) {
    return outcomeBanner(view);
  }
  const actor = view.creatures.find(
    (creature) => creature.id === view.active_actor
  );
  if (!actor) {
    return banner(
      'plain',
      null,
      'Waiting for the table',
      `Round ${view.round}`
    );
  }
  if (!isFriendly(view, actor)) {
    return banner(
      'foe',
      creatureLabel(actor.name, false),
      `${actor.name} is acting`,
      `Round ${view.round}`,
      {
        showDots: true
      }
    );
  }
  const tone = heroTone(view, actor.id);
  const initial = creatureLabel(actor.name, true);
  if (view.pending?.kind === 'reaction') {
    return banner(
      tone,
      initial,
      `${actor.name}, your reaction`,
      'Choose a reaction or skip',
      {
        economy: [{ label: 'Reaction', spent: false }]
      }
    );
  }
  return banner(
    tone,
    initial,
    `${actor.name}, your turn`,
    `Round ${view.round}`,
    {
      economy: economyOf(actor),
      canEndTurn: endTurnChoice(view.pending) !== null
    }
  );
}
