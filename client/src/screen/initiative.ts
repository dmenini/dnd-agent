import type { PartyView } from '../protocol/protocol';
import { creatureLabel, heroTone, isFriendly, type Tone } from './creatures';

export interface InitiativeEntry {
  id: string;
  name: string;
  side: 'hero' | 'foe';
  tone: Tone;
  label: string;
  current: boolean;
  down: boolean;
}

export function buildInitiative(view: PartyView): InitiativeEntry[] {
  const entries: InitiativeEntry[] = [];
  for (const id of view.turn_order) {
    const creature = view.creatures.find((candidate) => candidate.id === id);
    if (!creature) {
      continue;
    }
    const friendly = isFriendly(view, creature);
    entries.push({
      id,
      name: creature.name,
      side: friendly ? 'hero' : 'foe',
      tone: heroTone(view, id),
      label: creatureLabel(creature.name, friendly),
      current: id === view.active_actor,
      down: creature.health === 'down' || creature.dead
    });
  }
  return entries;
}
