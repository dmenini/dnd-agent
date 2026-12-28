import type { Cue } from '../../audio/manifest';
import type { SceneToken } from '../scene';

export type Cell = [number, number];

/** Which set of pain and death sounds a creature uses. */
export type Voice = 'male' | 'monster';

/** A creature position in cell units, absolute. `token` lets the renderer draw a ghost when the scene has none. */
export interface Pose {
  x: number;
  y: number;
  alpha: number;
  token?: SceneToken;
}

export type Mark =
  | { kind: 'trail'; segments: Cell[][]; alpha: number }
  | { kind: 'flash'; cell: Cell; color: number; alpha: number }
  | { kind: 'bolt'; from: Cell; to: Cell; color: number; alpha: number };

export type EffectStep = { durationMs: number } & (
  | { kind: 'slide'; actor: string; path: Cell[] }
  | { kind: 'teleport'; actor: string; from: Cell; to: Cell }
  | {
      kind: 'lunge';
      actor: string;
      at: Cell;
      toward: Cell;
      crit: boolean;
    }
  | {
      kind: 'shoot';
      actor: string;
      at: Cell;
      toward: Cell;
      /** A spell attack: the spell has its own sound. */
      silent?: true;
    }
  | { kind: 'dodge'; target: string; at: Cell; awayFrom: Cell }
  | {
      kind: 'blink';
      target: string;
      at: Cell;
      color: number;
      /** `null` for a heal: it has no pain voice. */
      voice: Voice | null;
    }
  | {
      kind: 'spell';
      caster: string;
      at: Cell;
      targets: Cell[];
      color: number;
    }
  | { kind: 'fade'; target: string; at: Cell; voice: Voice }
  /** A sound with no motion. Its duration is 0. */
  | { kind: 'cue'; cue: Cue }
  /** A silent pause, for example before the outcome banner. */
  | { kind: 'beat' }
);

export interface EffectGroup {
  steps: EffectStep[];
  /** Creatures to pin before the group plays: every mover and every dying foe. */
  starts: Record<string, { cell: Cell; token?: SceneToken }>;
}

export interface Frame {
  poses: Record<string, Pose>;
  marks: Mark[];
}
