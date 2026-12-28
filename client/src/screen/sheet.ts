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

export interface SlotDiamond {
  level: number;
  spent: boolean;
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
  slots: SlotDiamond[];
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

const SLOT_RESOURCE = /^spell_slot_(\d+)$/;

/** The most of each spell slot level seen so far per creature. The server sends only what is left, so the total is the best we saw. */
export function trackSlotMax(
  previous: Record<string, number>,
  view: PartyView
): Record<string, number> {
  let next = previous;
  for (const creature of view.creatures) {
    for (const [name, left] of Object.entries(
      creature.details?.resources ?? {}
    )) {
      const key = `${creature.id}:${name}`;
      if (SLOT_RESOURCE.test(name) && left > (next[key] ?? 0)) {
        next = { ...next, [key]: left };
      }
    }
  }
  return next;
}

function slotsOf(
  creatureId: string,
  resources: Record<string, number>,
  slotMax: Record<string, number>
): SlotDiamond[] {
  return Object.keys({ ...resources })
    .concat(
      Object.keys(slotMax)
        .filter((key) => key.startsWith(`${creatureId}:`))
        .map((key) => key.slice(creatureId.length + 1))
    )
    .filter((name, index, all) => all.indexOf(name) === index)
    .map((name) => ({ name, level: Number(SLOT_RESOURCE.exec(name)?.[1]) }))
    .filter((slot) => slot.level > 0)
    .sort((left, right) => left.level - right.level)
    .flatMap(({ name, level }) => {
      const left = resources[name] ?? 0;
      const total = Math.max(left, slotMax[`${creatureId}:${name}`] ?? 0);
      return Array.from({ length: total }, (_, index) => ({
        level,
        spent: index >= left
      }));
    });
}

function signed(value: number): string {
  return value >= 0 ? `+${value}` : String(value);
}

function factsOf(details: NonNullable<CreatureView['details']>): string[] {
  const attacks = details.attacks.map(
    (attack) => `${attack.name} ${signed(attack.to_hit)} ${attack.damage}`
  );
  const resources = Object.entries(details.resources)
    .filter(([name]) => !SLOT_RESOURCE.test(name))
    .map(([name, left]) => `${humanize(name)} ${left}`);
  return [...attacks, ...resources];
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

export function buildSheet(
  view: PartyView,
  heroId: string,
  slotMax: Record<string, number> = {}
): SheetModel | null {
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
    slots: slotsOf(hero.id, hero.details.resources, slotMax),
    conditions: hero.conditions,
    party: view.creatures
      .filter(
        (creature) => isFriendly(view, creature) && creature.id !== hero.id
      )
      .sort((left, right) => left.id.localeCompare(right.id))
      .map((creature) => partyRow(view, creature))
  };
}
