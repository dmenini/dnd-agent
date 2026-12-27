import type { Cell, PartyView } from '../protocol/protocol';
import type { Chip } from '../screen/chips';
import { isFriendly } from '../screen/creatures';

export interface FoeTarget {
  id: string;
  cell: Cell;
  /** Attack and use chips aimed at this foe, in server order. */
  chips: Chip[];
}

/** The living foes that an attack or use chip can hit, with those chips. Reactions are not board actions. */
export function foeTargets(view: PartyView, chips: Chip[]): FoeTarget[] {
  const chipsByFoe = new Map<string, Chip[]>();
  for (const chip of chips) {
    if (chip.choice.type !== 'attack' && chip.choice.type !== 'use') {
      continue;
    }
    const target = chip.choice.target;
    chipsByFoe.set(target, [...(chipsByFoe.get(target) ?? []), chip]);
  }
  return view.creatures
    .filter(
      (creature) =>
        !isFriendly(view, creature) &&
        !creature.dead &&
        chipsByFoe.has(creature.id)
    )
    .map((creature) => ({
      id: creature.id,
      cell: creature.position,
      chips: chipsByFoe.get(creature.id)!
    }));
}
