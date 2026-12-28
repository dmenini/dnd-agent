import type { EffectStep } from '../map/effects/types';
import type { Cue } from './manifest';

/** The sound a step plays when it starts, or `null` for a silent step. */
export function cueFor(step: EffectStep): Cue | null {
  switch (step.kind) {
    case 'lunge':
      // The swing is silent: a hit has the pain voice, a miss has the swish.
      return null;
    case 'shoot':
      return step.silent ? null : 'bow';
    case 'dodge':
      return 'miss';
    case 'teleport':
      return 'teleport';
    case 'spell':
      return 'spell';
    case 'blink':
      if (step.voice === null) {
        return 'heal';
      }
      return step.voice === 'male' ? 'pain_male' : 'pain_monster';
    case 'fade':
      return step.voice === 'male' ? 'death_male' : 'death_monster';
    case 'cue':
      return step.cue;
    case 'slide':
    case 'beat':
      return null;
  }
}
