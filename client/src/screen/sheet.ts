import type { CreatureView, PartyView } from '../protocol/protocol';
import {
  healthWord,
  heroTone,
  humanize,
  isFriendly,
  type Tone
} from './creatures';

export interface PartyRow {
  id: string;
  name: string;
  tone: Tone;
  hp: number | null;
  maxHp: number | null;
  health: string;
  deathSaves: { successes: number; failures: number } | null;
}

export interface SheetModel {
  id: string;
  name: string;
  tone: Tone;
  ac: number;
  hp: number;
  maxHp: number;
  hpPercent: number;
  facts: string[];
  conditions: string[];
  party: PartyRow[];
}

function friendlyIds(view: PartyView): string[] {
  return view.creatures
    .filter((creature) => isFriendly(view, creature))
    .map((creature) => creature.id)
    .sort();
}

/** The active hero; during an NPC turn the hero shown before; else the first hero by id. */
export function pickSheetHero(
  view: PartyView,
  previousId: string | null
): string | null {
  const heroIds = friendlyIds(view);
  if (view.active_actor !== null && heroIds.includes(view.active_actor)) {
    return view.active_actor;
  }
  if (previousId !== null && heroIds.includes(previousId)) {
    return previousId;
  }
  return heroIds[0] ?? null;
}

function signed(value: number): string {
  return value >= 0 ? `+${value}` : String(value);
}

function factsOf(details: NonNullable<CreatureView['details']>): string[] {
  const facts = details.attacks.map(
    (attack) => `${attack.name} ${signed(attack.to_hit)} · ${attack.damage}`
  );
  const resources = Object.entries(details.resources).map(
    ([name, left]) => `${humanize(name)} ${left}`
  );
  return resources.length > 0 ? [...facts, resources.join(' · ')] : facts;
}

function partyRow(view: PartyView, creature: CreatureView): PartyRow {
  const details = creature.details;
  const downed =
    creature.health === 'down' && !creature.dead && details !== null;
  return {
    id: creature.id,
    name: creature.name,
    tone: heroTone(view, creature.id),
    hp: details?.hp ?? null,
    maxHp: details?.max_hp ?? null,
    health: healthWord(creature.health),
    deathSaves: downed
      ? {
          successes: details.death_saves.successes,
          failures: details.death_saves.failures
        }
      : null
  };
}

export function buildSheet(view: PartyView, heroId: string): SheetModel | null {
  const hero = view.creatures.find((creature) => creature.id === heroId);
  if (!hero || !hero.details) {
    return null;
  }
  const { hp, max_hp: maxHp, ac } = hero.details;
  return {
    id: hero.id,
    name: hero.name,
    tone: heroTone(view, hero.id),
    ac,
    hp,
    maxHp,
    hpPercent: Math.min(100, Math.max(0, (100 * hp) / maxHp)),
    facts: factsOf(hero.details),
    conditions: hero.conditions,
    party: view.creatures
      .filter(
        (creature) => isFriendly(view, creature) && creature.id !== hero.id
      )
      .sort((left, right) => left.id.localeCompare(right.id))
      .map((creature) => partyRow(view, creature))
  };
}
