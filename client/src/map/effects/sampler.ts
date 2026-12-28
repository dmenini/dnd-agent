import { NEUTRAL_COLOR } from './palette';
import type { Cell, EffectStep, Frame, Mark, Pose } from './types';

const LUNGE_PULL_BACK = 0.2;
const LUNGE_REACH = 0.5;
const LUNGE_CRIT_REACH = 0.8;
const SHOOT_SHAKE = 0.08;
const SHOOT_SHAKES = 4;
const DODGE_SHIFT = 0.35;
const BLINK_COUNT = 3;

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function lerp(from: number, to: number, amount: number): number {
  return from + (to - from) * amount;
}

function pose(x: number, y: number, alpha = 1): Pose {
  return { x, y, alpha };
}

function isAdjacent(first: Cell, second: Cell): boolean {
  return (
    Math.max(Math.abs(first[0] - second[0]), Math.abs(first[1] - second[1])) <=
    1
  );
}

/** Unit vector from one cell to another. Zero when the cells match. */
function directionBetween(from: Cell, to: Cell): [number, number] {
  const deltaX = to[0] - from[0];
  const deltaY = to[1] - from[1];
  const length = Math.hypot(deltaX, deltaY);
  return length === 0 ? [0, 0] : [deltaX / length, deltaY / length];
}

/** Linear interpolation across `[progress, value]` keyframes sorted by progress. */
function keyframes(frames: [number, number][], progress: number): number {
  for (let index = 1; index < frames.length; index += 1) {
    const [endProgress, endValue] = frames[index];
    if (progress <= endProgress) {
      const [startProgress, startValue] = frames[index - 1];
      return lerp(
        startValue,
        endValue,
        (progress - startProgress) / (endProgress - startProgress)
      );
    }
  }
  return frames[frames.length - 1][1];
}

/** The trail is faint so it never hides the token above it. */
const TRAIL_MAX_ALPHA = 0.3;

/** Splits cells into runs of adjacent cells. A gap (a teleport or a jump) starts a new run. */
function splitAtGaps(cells: Cell[]): Cell[][] {
  const segments: Cell[][] = [];
  for (const cell of cells) {
    const current = segments[segments.length - 1];
    if (current && isAdjacent(current[current.length - 1], cell)) {
      current.push(cell);
    } else {
      segments.push([cell]);
    }
  }
  return segments;
}

function sampleSlide(actor: string, path: Cell[], progress: number): Frame {
  if (path.length < 2) {
    const only = path[0] ?? [0, 0];
    return { poses: { [actor]: pose(only[0], only[1]) }, marks: [] };
  }
  const position = progress * (path.length - 1);
  const index = Math.min(Math.floor(position), path.length - 2);
  const amount = position - index;
  const from = path[index];
  const to = path[index + 1];
  let x: number;
  let y: number;
  if (isAdjacent(from, to)) {
    x = lerp(from[0], to[0], amount);
    y = lerp(from[1], to[1], amount);
  } else {
    const landed = amount >= 0.5 ? to : from;
    [x, y] = landed;
  }
  // Only cells fully behind the mover: the cell it is leaving (or standing on) stays clear.
  const passed = path.slice(0, Math.min(Math.floor(position), path.length));
  return {
    poses: { [actor]: pose(x, y) },
    marks: [
      {
        kind: 'trail',
        segments: splitAtGaps(passed),
        alpha: TRAIL_MAX_ALPHA * (1 - progress)
      }
    ]
  };
}

function sampleTeleport(
  actor: string,
  from: Cell,
  to: Cell,
  progress: number
): Frame {
  const arrived = progress >= 0.5;
  const cell = arrived ? to : from;
  const alpha = arrived ? 1 - (progress - 0.5) * 2 : 1 - progress * 2;
  return {
    poses: { [actor]: pose(cell[0], cell[1]) },
    marks: [{ kind: 'flash', cell, color: NEUTRAL_COLOR, alpha }]
  };
}

function sampleLunge(
  actor: string,
  at: Cell,
  toward: Cell,
  crit: boolean,
  progress: number
): Frame {
  const [directionX, directionY] = directionBetween(at, toward);
  const reach = crit ? LUNGE_CRIT_REACH : LUNGE_REACH;
  const offset = keyframes(
    [
      [0, 0],
      [0.3, -LUNGE_PULL_BACK],
      [0.5, reach],
      [1, 0]
    ],
    progress
  );
  return {
    poses: {
      [actor]: pose(at[0] + directionX * offset, at[1] + directionY * offset)
    },
    marks: []
  };
}

function sampleShoot(
  actor: string,
  at: Cell,
  toward: Cell,
  progress: number
): Frame {
  const shake =
    SHOOT_SHAKE *
    (1 - progress) *
    Math.sin(progress * SHOOT_SHAKES * 2 * Math.PI);
  return {
    poses: { [actor]: pose(at[0] + shake, at[1]) },
    marks: [
      {
        kind: 'bolt',
        from: at,
        to: toward,
        color: NEUTRAL_COLOR,
        alpha: 1 - progress
      }
    ]
  };
}

function sampleDodge(
  target: string,
  at: Cell,
  awayFrom: Cell,
  progress: number
): Frame {
  const [directionX, directionY] = directionBetween(awayFrom, at);
  const [sideX, sideY] =
    directionX === 0 && directionY === 0 ? [1, 0] : [-directionY, directionX];
  const offset = Math.sin(progress * Math.PI) * DODGE_SHIFT;
  return {
    poses: { [target]: pose(at[0] + sideX * offset, at[1] + sideY * offset) },
    marks: []
  };
}

function sampleBlink(
  target: string,
  at: Cell,
  color: number,
  progress: number
): Frame {
  const phase = Math.min(
    Math.floor(progress * BLINK_COUNT * 2),
    BLINK_COUNT * 2 - 1
  );
  return {
    poses: { [target]: pose(at[0], at[1]) },
    marks: [{ kind: 'flash', cell: at, color, alpha: phase % 2 === 0 ? 1 : 0 }]
  };
}

function sampleSpell(
  caster: string,
  at: Cell,
  targets: Cell[],
  color: number,
  progress: number
): Frame {
  const boltAlpha = Math.max(0, 1 - progress * 2);
  const flashAlpha = progress < 0.5 ? 0 : 1 - (progress - 0.5) * 2;
  const marks: Mark[] = [
    ...(targets.length === 0
      ? [
          {
            kind: 'flash',
            cell: at,
            color,
            alpha: 1 - progress
          } as Mark
        ]
      : []),
    ...targets.map((to): Mark => ({
      kind: 'bolt',
      from: at,
      to,
      color,
      alpha: boltAlpha
    })),
    ...targets.map((cell): Mark => ({
      kind: 'flash',
      cell,
      color,
      alpha: flashAlpha
    }))
  ];
  return { poses: { [caster]: pose(at[0], at[1]) }, marks };
}

/** The frame of a step at `progress` (clamped to 0..1). Poses are absolute cells for the creatures the step involves. */
export function sampleStep(step: EffectStep, progress: number): Frame {
  const clamped = clamp01(progress);
  switch (step.kind) {
    case 'slide':
      return sampleSlide(step.actor, step.path, clamped);
    case 'teleport':
      return sampleTeleport(step.actor, step.from, step.to, clamped);
    case 'lunge':
      return sampleLunge(step.actor, step.at, step.toward, step.crit, clamped);
    case 'shoot':
      return sampleShoot(step.actor, step.at, step.toward, clamped);
    case 'dodge':
      return sampleDodge(step.target, step.at, step.awayFrom, clamped);
    case 'blink':
      return sampleBlink(step.target, step.at, step.color, clamped);
    case 'spell':
      return sampleSpell(
        step.caster,
        step.at,
        step.targets,
        step.color,
        clamped
      );
    case 'fade':
      return {
        poses: { [step.target]: pose(step.at[0], step.at[1], 1 - clamped) },
        marks: []
      };
    case 'cue':
    case 'beat':
      return { poses: {}, marks: [] };
  }
}
