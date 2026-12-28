import type { CreatureView, PartyView } from '../protocol/protocol';
import { STRINGS } from '../strings';
import { endTurnChoice } from './chips';
import { creatureLabel, heroTone, isFriendly, type Tone } from './creatures';

export interface EconomyPill {
  label: string;
  spent: boolean;
  /** The pill this cast pays for; drawn with a mist outline. */
  casting?: boolean;
}

export interface CastingInfo {
  name: string;
  slot: number | null;
  cost: string;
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
  /** Play the entrance animation: set for the outcome banner. */
  reveal: boolean;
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
    reveal: false,
    ...rest
  };
}

function outcomeBanner(view: PartyView): BannerModel {
  const outcome = view.outcome!;
  const won = outcome.winner === view.party;
  const [tone, title] =
    outcome.result === 'disengaged'
      ? (['plain', STRINGS.banner.breaksOff] as const)
      : won
        ? (['verd', STRINGS.banner.victory] as const)
        : (['ember', STRINGS.banner.defeat] as const);
  return banner(tone, null, title, STRINGS.round(outcome.round), {
    canStartNewFight: true,
    reveal: true
  });
}

function economyOf(actor: CreatureView, casting?: CastingInfo): EconomyPill[] {
  const budget = actor.details?.budget;
  if (!budget) {
    return [];
  }
  return [
    {
      label: STRINGS.economy.action,
      spent: budget.actions === 0,
      casting: casting?.cost === 'action'
    },
    {
      label: STRINGS.economy.bonusAction,
      spent: budget.bonus_actions === 0,
      casting: casting?.cost === 'bonus_action'
    },
    {
      label: STRINGS.economy.reaction,
      spent: !budget.reaction_available,
      casting: casting?.cost === 'reaction'
    },
    {
      label: STRINGS.economy.movementLeft(budget.movement_left_ft),
      spent: budget.movement_left_ft === 0
    }
  ];
}

export function buildBanner(
  view: PartyView,
  casting?: CastingInfo
): BannerModel {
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
      STRINGS.banner.waiting,
      STRINGS.round(view.round)
    );
  }
  if (!isFriendly(view, actor)) {
    return banner(
      'foe',
      creatureLabel(actor.name, false),
      STRINGS.banner.isActing(actor.name),
      STRINGS.round(view.round),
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
      STRINGS.banner.yourReaction(actor.name),
      STRINGS.banner.reactionHint,
      {
        economy: [{ label: STRINGS.economy.reaction, spent: false }]
      }
    );
  }
  return banner(
    tone,
    initial,
    STRINGS.banner.yourTurn(actor.name),
    casting
      ? STRINGS.banner.casting(casting.name, casting.slot)
      : STRINGS.round(view.round),
    {
      economy: economyOf(actor, casting),
      canEndTurn: endTurnChoice(view.pending) !== null
    }
  );
}
