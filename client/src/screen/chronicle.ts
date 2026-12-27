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
    return `${total} vs AC ${targetAc}, `;
  }
  if (total !== null) {
    return `rolls ${total}, `;
  }
  return targetAc !== null ? `AC ${targetAc}, ` : '';
}

function attackLine(
  event: Extract<Event, { type: 'attack_rolled' }>,
  nameOf: NameOf
): string {
  const roll = rollText(event.total, event.target_ac);
  const outcome = event.crit ? 'critical hit' : event.hit ? 'hit' : 'miss';
  return `${nameOf(event.actor)} attacks ${nameOf(event.target)}: ${roll}${outcome}`;
}

/** A short mechanics line for an event, or null for bookkeeping events. */
export function describeEvent(event: Event, nameOf: NameOf): string | null {
  switch (event.type) {
    case 'moved':
      return `${nameOf(event.actor)} moves ${event.feet} ft`;
    case 'attack_rolled':
      return attackLine(event, nameOf);
    case 'damage_dealt':
      return `${nameOf(event.target)} takes ${event.amount} ${event.damage_type} damage`;
    case 'healed':
      return `${nameOf(event.target)} regains ${event.amount} HP`;
    case 'creature_downed':
      return `${nameOf(event.target)} ${event.dead ? 'dies' : 'goes down'}`;
    case 'death_save_rolled':
      return `${nameOf(event.actor)} rolls a death save: ${event.roll}`;
    case 'saving_throw_rolled':
      return `${nameOf(event.actor)} saves against DC ${event.dc}: ${event.success ? 'success' : 'fail'}`;
    case 'condition_added':
      return `${nameOf(event.target)} is ${event.condition}`;
    case 'condition_removed':
      return `${nameOf(event.target)} is no longer ${event.condition}`;
    case 'action_taken':
      return `${nameOf(event.actor)} uses ${event.action.replace(/_/g, ' ')}`;
    case 'encounter_ended':
      return 'The fight ends';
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
