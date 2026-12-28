import { sfx } from './sfx';

const GESTURES = [
  'pointerdown',
  'pointerup',
  'touchend',
  'keydown',
  'click'
] as const;

/**
 * Browsers block audio until the user acts, and a touch only counts on release. Keep trying on every
 * click, touch or key press until the sounds can run.
 */
export function unlockOnFirstGesture(
  target: EventTarget = window,
  engine: { running: boolean; unlock: () => Promise<void> } = sfx
): void {
  const unlock = (): void => {
    if (engine.running) {
      for (const gesture of GESTURES) {
        target.removeEventListener(gesture, unlock);
      }
      return;
    }
    void engine.unlock();
  };
  for (const gesture of GESTURES) {
    target.addEventListener(gesture, unlock);
  }
}
