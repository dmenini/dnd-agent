import { expect, it, vi } from 'vitest';
import { unlockOnFirstGesture } from '../../../src/audio/unlockOnFirstGesture';

function makeEngine() {
  return { running: false, unlock: vi.fn(async () => undefined) };
}

it('unlockOnFirstGesture_unlocks_on_a_pointer_press_and_a_key_press', () => {
  const target = new EventTarget();
  const engine = makeEngine();
  unlockOnFirstGesture(target, engine);
  target.dispatchEvent(new Event('pointerdown'));
  target.dispatchEvent(new Event('keydown'));
  expect(engine.unlock).toHaveBeenCalledTimes(2);
});

it('unlockOnFirstGesture_unlocks_on_a_touch_release_and_a_click', () => {
  const target = new EventTarget();
  const engine = makeEngine();
  unlockOnFirstGesture(target, engine);
  target.dispatchEvent(new Event('touchend'));
  target.dispatchEvent(new Event('pointerup'));
  target.dispatchEvent(new Event('click'));
  expect(engine.unlock).toHaveBeenCalledTimes(3);
});

it('unlockOnFirstGesture_stops_listening_once_the_engine_runs', () => {
  const target = new EventTarget();
  const engine = makeEngine();
  unlockOnFirstGesture(target, engine);
  target.dispatchEvent(new Event('pointerdown'));
  engine.running = true;
  target.dispatchEvent(new Event('pointerdown'));
  target.dispatchEvent(new Event('pointerdown'));
  expect(engine.unlock).toHaveBeenCalledTimes(1);
});
