import { sfx } from './sfx';

const GESTURES = ['pointerdown', 'keydown'] as const;

/** Browsers block audio until the user acts: unlock the sounds on the first click or key press. */
export function unlockOnFirstGesture(
  target: EventTarget = window,
  engine: { unlock: () => Promise<void> } = sfx
): void {
  const unlock = (): void => {
    for (const gesture of GESTURES) {
      target.removeEventListener(gesture, unlock);
    }
    void engine.unlock();
  };
  for (const gesture of GESTURES) {
    target.addEventListener(gesture, unlock);
  }
}
