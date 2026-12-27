import type { Choice } from '../protocol/protocol';
import type { Chip } from './chips';

export type KeyAction = { type: 'choose'; choice: Choice } | null;

export interface KeyInput {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  typing: boolean;
}

/** Maps a key press to a choice: 1 to 9 pick a chip, E ends the turn. */
export function keyAction(
  event: KeyInput,
  chips: Chip[],
  endTurn: Choice | null
): KeyAction {
  if (event.ctrlKey || event.metaKey || event.altKey || event.typing) {
    return null;
  }
  if (event.key.toLowerCase() === 'e') {
    return endTurn === null ? null : { type: 'choose', choice: endTurn };
  }
  const chip = chips.find((candidate) => String(candidate.key) === event.key);
  return chip ? { type: 'choose', choice: chip.choice } : null;
}
