import { expect, it, vi } from 'vitest';
import { unlockOnFirstGesture } from '../../../src/audio/unlockOnFirstGesture';

it('unlockOnFirstGesture_unlocks_once_on_the_first_pointerdown', () => {
  const target = new EventTarget();
  const engine = { unlock: vi.fn(async () => undefined) };
  unlockOnFirstGesture(target, engine);
  target.dispatchEvent(new Event('pointerdown'));
  target.dispatchEvent(new Event('keydown'));
  target.dispatchEvent(new Event('pointerdown'));
  expect(engine.unlock).toHaveBeenCalledTimes(1);
});

it('unlockOnFirstGesture_also_unlocks_on_a_key_press', () => {
  const target = new EventTarget();
  const engine = { unlock: vi.fn(async () => undefined) };
  unlockOnFirstGesture(target, engine);
  target.dispatchEvent(new Event('keydown'));
  expect(engine.unlock).toHaveBeenCalledTimes(1);
});
