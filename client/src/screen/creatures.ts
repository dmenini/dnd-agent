import type { CreatureView, PartyView } from '../protocol/protocol';

export type Tone = 'ember' | 'verd' | 'bronze';

const HERO_TONES: Tone[] = ['ember', 'verd'];

export function isFriendly(view: PartyView, creature: CreatureView): boolean {
  return creature.party === view.party;
}

/** Friendly creatures sorted by id: the first is ember, the second verd, the rest bronze. */
export function heroTone(view: PartyView, creatureId: string): Tone {
  const heroIds = view.creatures
    .filter((creature) => isFriendly(view, creature))
    .map((creature) => creature.id)
    .sort();
  return HERO_TONES[heroIds.indexOf(creatureId)] ?? 'bronze';
}

/** A hero shows its initial; a foe shows the trailing number of its name, or its initial. */
export function creatureLabel(
  creature: CreatureView,
  friendly: boolean
): string {
  const initial = creature.name.charAt(0).toUpperCase();
  if (friendly) {
    return initial;
  }
  const trailingNumber = /(\d+)\s*$/.exec(creature.name);
  return trailingNumber ? trailingNumber[1]! : initial;
}

/** Names of creatures in view and of those seen earlier; the server's `unknown` reads as "Someone". */
export function nameLookup(view: PartyView): (creatureId: string) => string {
  const names = new Map<string, string>();
  view.last_seen.forEach((sighting) =>
    names.set(sighting.creature, sighting.name)
  );
  view.creatures.forEach((creature) => names.set(creature.id, creature.name));
  return (creatureId) =>
    names.get(creatureId) ??
    (creatureId === 'unknown' ? 'Someone' : creatureId);
}

const HEALTH_WORDS: Record<CreatureView['health'], string> = {
  unhurt: 'unhurt',
  hurt: 'hurt',
  bloodied: 'bloodied',
  near_death: 'near death',
  down: 'down'
};

export function healthWord(health: CreatureView['health']): string {
  return HEALTH_WORDS[health];
}

/** Turns a content id such as `second_wind` into text to read: "Second wind". */
export function humanize(id: string): string {
  const words = id.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}
