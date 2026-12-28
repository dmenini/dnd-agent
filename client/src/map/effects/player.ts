import type { SceneToken } from '../scene';
import { sampleStep } from './sampler';
import type { Cell, EffectGroup, EffectStep, Frame, Pose } from './types';

/** Queued time above this many ms makes the player run faster. */
const CATCH_UP_THRESHOLD_MS = 1500;
const MAX_SPEED = 4;

interface Pin {
  cell: Cell;
  token?: SceneToken;
  alpha: number;
}

function involved(step: EffectStep): string | null {
  switch (step.kind) {
    case 'slide':
    case 'teleport':
      return step.actor;
    case 'fade':
      return step.target;
    default:
      return null;
  }
}

function emptyFrame(): Frame {
  return { poses: {}, marks: [] };
}

interface PlayerOptions {
  /** Called once as each step becomes the current one, also for steps that end in the same tick. */
  onStepStart?: (step: EffectStep) => void;
  onSkip?: () => void;
}

/** Plays queued effect steps one at a time; time only comes from `tick`. */
export class EffectPlayer {
  private headStarted = false;
  private queue: EffectStep[] = [];
  private pins = new Map<string, Pin>();
  private elapsedMs = 0;
  private lastFrameEmpty = true;

  constructor(private readonly options: PlayerOptions = {}) {}

  get busy(): boolean {
    return this.queue.length > 0;
  }

  enqueue(group: EffectGroup): void {
    for (const [id, start] of Object.entries(group.starts)) {
      const existing = this.pins.get(id);
      if (existing) {
        // Keep the pin's cell, but learn the token a later group knows.
        if (!existing.token && start.token) existing.token = start.token;
        continue;
      }
      this.pins.set(id, { cell: start.cell, token: start.token, alpha: 1 });
    }
    this.queue.push(...group.steps);
  }

  skip(): void {
    this.queue = [];
    this.pins.clear();
    this.elapsedMs = 0;
    this.lastFrameEmpty = false;
    this.headStarted = false;
    this.options.onSkip?.();
  }

  tick(deltaMs: number): Frame | null {
    if (this.queue.length > 0) this.advance(deltaMs);
    if (this.queue.length === 0) {
      this.pins.clear();
      this.elapsedMs = 0;
      if (this.lastFrameEmpty) return null;
      this.lastFrameEmpty = true;
      return emptyFrame();
    }
    this.lastFrameEmpty = false;
    return this.compose();
  }

  private remainingMs(): number {
    let total = -this.elapsedMs;
    for (const step of this.queue) total += Math.max(step.durationMs, 0);
    return Math.max(total, 0);
  }

  private advance(deltaMs: number): void {
    const remaining = this.remainingMs();
    const speed =
      remaining > CATCH_UP_THRESHOLD_MS
        ? Math.min(MAX_SPEED, remaining / CATCH_UP_THRESHOLD_MS)
        : 1;
    let budget = Math.max(deltaMs, 0) * speed;
    while (this.queue.length > 0) {
      if (!this.headStarted) {
        this.headStarted = true;
        this.options.onStepStart?.(this.queue[0]);
      }
      const duration = Math.max(this.queue[0].durationMs, 0);
      const left = duration - this.elapsedMs;
      if (budget < left) {
        this.elapsedMs += budget;
        return;
      }
      budget -= left;
      this.finishStep();
    }
  }

  private finishStep(): void {
    const step = this.queue.shift()!;
    this.elapsedMs = 0;
    this.headStarted = false;
    const id = involved(step);
    if (id !== null) {
      const pin = this.pins.get(id);
      if (pin) {
        if (step.kind === 'slide') pin.cell = step.path[step.path.length - 1];
        else if (step.kind === 'teleport') pin.cell = step.to;
        else pin.alpha = 0;
      }
    }
    const stillInvolved = new Set(this.queue.map(involved));
    for (const pinned of [...this.pins.keys()]) {
      if (!stillInvolved.has(pinned)) this.pins.delete(pinned);
    }
  }

  private compose(): Frame {
    const poses: Record<string, Pose> = {};
    for (const [id, pin] of this.pins) {
      poses[id] = {
        x: pin.cell[0],
        y: pin.cell[1],
        alpha: pin.alpha,
        ...(pin.token ? { token: pin.token } : {})
      };
    }
    const step = this.queue[0];
    const progress =
      step.durationMs > 0 ? Math.min(this.elapsedMs / step.durationMs, 1) : 1;
    const sampled = sampleStep(step, progress);
    for (const [id, pose] of Object.entries(sampled.poses)) {
      const token = poses[id]?.token;
      poses[id] = { ...pose, ...(token ? { token } : {}) };
    }
    return { poses, marks: sampled.marks };
  }
}
