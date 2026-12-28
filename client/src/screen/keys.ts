import type { Choice } from '../protocol/protocol';
import type { Chip, Intent } from './chips';

export type KeyAction =
  { type: 'choose'; choice: Choice } | { type: 'begin'; intent: Intent } | null;

export interface KeyInput {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  typing: boolean;
  /** True while an intent or an aim step is open: the tray has replaced the chips. */
  intentOpen?: boolean;
}

/** Maps a key press to a choice or an intent: 1 to 9 pick a chip, E ends the turn. */
export function keyAction(
  event: KeyInput,
  chips: Chip[],
  endTurn: Choice | null
): KeyAction {
  if (event.ctrlKey || event.metaKey || event.altKey || event.typing) {
    return null;
  }
  if (event.intentOpen) {
    return null;
  }
  if (event.key.toLowerCase() === 'e') {
    return endTurn === null ? null : { type: 'choose', choice: endTurn };
  }
  const chip = chips.find((candidate) => String(candidate.key) === event.key);
  if (!chip) {
    return null;
  }
  if (chip.intent !== null) {
    return { type: 'begin', intent: chip.intent };
  }
  return chip.choice === null ? null : { type: 'choose', choice: chip.choice };
}
