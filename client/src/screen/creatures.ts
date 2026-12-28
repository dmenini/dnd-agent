import type { CreatureView, PartyView } from '../protocol/protocol';
import { STRINGS } from '../strings';

export type Tone = 'ember' | 'verd' | 'mist' | 'bronze';

const HERO_TONES: Tone[] = ['ember', 'verd', 'mist'];

export function isFriendly(view: PartyView, creature: CreatureView): boolean {
  return creature.party === view.party;
}

/** Friendly creatures sorted by id: the first is ember, the second verd, the third mist, the rest bronze. */
export function heroTone(view: PartyView, creatureId: string): Tone {
  const heroIds = view.creatures
    .filter((creature) => isFriendly(view, creature))
    .map((creature) => creature.id)
    .sort();
  return HERO_TONES[heroIds.indexOf(creatureId)] ?? 'bronze';
}

/** A hero shows its initial; a foe shows its initial and the trailing number of its name ("W1"), so Wolf 1 and Bandit 1 differ. */
export function creatureLabel(name: string, friendly: boolean): string {
  const initial = name.charAt(0).toUpperCase();
  if (friendly) {
    return initial;
  }
  const trailingNumber = /(\d+)\s*$/.exec(name);
  return trailingNumber ? `${initial}${trailingNumber[1]}` : initial;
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
    (creatureId === 'unknown' ? STRINGS.someone : creatureId);
}

export function healthWord(health: CreatureView['health']): string {
  return STRINGS.health[health];
}

/** Turns a content id such as `second_wind` into text to read: "Second wind". */
export function humanize(id: string): string {
  const words = id.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}
