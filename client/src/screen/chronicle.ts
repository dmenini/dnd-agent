import { STRINGS } from '../strings';
import type { LogEntry } from '../stores/GameStore';

export type Event = Extract<LogEntry, { type: 'events' }>['events'][number];

export type ChronicleItem =
  | { kind: 'round'; round: number }
  | { kind: 'narration'; actor: string; text: string }
  | { kind: 'say'; text: string }
  | { kind: 'line'; text: string };

type NameOf = (id: string) => string;

/** The server hides the total from the target's side and the AC from the attacker's side. */
function rollText(total: number | null, targetAc: number | null): string {
  if (total !== null && targetAc !== null) {
    return STRINGS.chronicle.rollBoth(total, targetAc);
  }
  if (total !== null) {
    return STRINGS.chronicle.rollTotal(total);
  }
  return targetAc !== null ? STRINGS.chronicle.rollArmorClass(targetAc) : '';
}

function attackLine(
  event: Extract<Event, { type: 'attack_rolled' }>,
  nameOf: NameOf
): string {
  const roll = rollText(event.total, event.target_ac);
  const outcome = event.crit
    ? STRINGS.chronicle.criticalHit
    : event.hit
      ? STRINGS.chronicle.hit
      : STRINGS.chronicle.miss;
  return STRINGS.chronicle.attacks(
    nameOf(event.actor),
    nameOf(event.target),
    roll,
    outcome
  );
}

/** A short mechanics line for an event, or null for bookkeeping events. */
export function describeEvent(event: Event, nameOf: NameOf): string | null {
  switch (event.type) {
    case 'moved':
      return STRINGS.chronicle.moves(nameOf(event.actor), event.feet);
    case 'attack_rolled':
      return attackLine(event, nameOf);
    case 'damage_dealt':
      return STRINGS.chronicle.takesDamage(
        nameOf(event.target),
        event.amount,
        event.damage_type
      );
    case 'healed':
      return STRINGS.chronicle.regains(nameOf(event.target), event.amount);
    case 'creature_downed':
      return event.dead
        ? STRINGS.chronicle.dies(nameOf(event.target))
        : STRINGS.chronicle.goesDown(nameOf(event.target));
    case 'death_save_rolled':
      return STRINGS.chronicle.deathSave(nameOf(event.actor), event.roll);
    case 'saving_throw_rolled':
      return STRINGS.chronicle.savingThrow(
        nameOf(event.actor),
        event.dc,
        event.success
      );
    case 'condition_added':
      return STRINGS.chronicle.conditionAdded(
        nameOf(event.target),
        event.condition
      );
    case 'condition_removed':
      return STRINGS.chronicle.conditionRemoved(
        nameOf(event.target),
        event.condition
      );
    case 'action_taken':
      return STRINGS.chronicle.usesAction(
        nameOf(event.actor),
        event.action.replace(/_/g, ' ')
      );
    case 'encounter_ended':
      return STRINGS.chronicle.fightEnds;
    default:
      return null;
  }
}

export function buildChronicle(
  log: LogEntry[],
  nameOf: NameOf
): ChronicleItem[] {
  const items: ChronicleItem[] = [];
  let lastRound: number | null = null;
  for (const entry of log) {
    if (entry.type === 'narration') {
      items.push({ kind: 'narration', actor: entry.actor, text: entry.text });
    } else if (entry.type === 'say') {
      items.push({ kind: 'say', text: entry.text });
    } else {
      for (const event of entry.events) {
        if (event.type === 'turn_started' && event.round !== lastRound) {
          lastRound = event.round;
          items.push({ kind: 'round', round: event.round });
        }
        const text = describeEvent(event, nameOf);
        if (text !== null) {
          items.push({ kind: 'line', text });
        }
      }
    }
  }
  return items;
}
