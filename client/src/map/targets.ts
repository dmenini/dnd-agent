import type { Cell, PartyView } from '../protocol/protocol';
import type { Chip } from '../screen/chips';
import { isFriendly } from '../screen/creatures';

export interface FoeTarget {
  id: string;
  cell: Cell;
  /** Direct attack and use choices aimed at this foe, in server order. */
  chips: Chip[];
}

/** The living foes that an attack or use choice can hit, with those chips. Reactions are not board actions. */
export function foeTargets(
  view: PartyView,
  foeChips: Map<string, Chip[]>
): FoeTarget[] {
  return view.creatures
    .filter(
      (creature) =>
        !isFriendly(view, creature) &&
        !creature.dead &&
        (foeChips.get(creature.id)?.length ?? 0) > 0
    )
    .map((creature) => ({
      id: creature.id,
      cell: creature.position,
      chips: foeChips.get(creature.id)!
    }));
}
