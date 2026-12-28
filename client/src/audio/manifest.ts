export type Cue =
  | 'melee'
  | 'bow'
  | 'miss'
  | 'pain_male'
  | 'pain_monster'
  | 'heal'
  | 'spell'
  | 'teleport'
  | 'death_male'
  | 'death_monster'
  | 'win'
  | 'lose';

export interface CueSpec {
  /** File names under `SFX_BASE`; `play` picks one at random. */
  files: string[];
  gain: number;
  /** Play at most this many seconds of the file. */
  maxSeconds?: number;
}

export const SFX_BASE = '/sfx/';

function numbered(prefix: string, count: number): string[] {
  return Array.from(
    { length: count },
    (_, index) => `${prefix}-${index + 1}.wav`
  );
}

export const CUES: Record<Cue, CueSpec> = {
  melee: { files: numbered('melee', 2), gain: 1 },
  bow: { files: ['bow.wav'], gain: 1 },
  miss: { files: ['miss.wav'], gain: 1 },
  pain_male: { files: numbered('pain-male', 7), gain: 1 },
  pain_monster: { files: numbered('pain-monster', 6), gain: 1 },
  heal: { files: ['heal.wav'], gain: 1, maxSeconds: 1.2 },
  spell: { files: ['spell.wav'], gain: 1 },
  teleport: { files: ['teleport.wav'], gain: 1 },
  death_male: { files: numbered('death-male', 2), gain: 1 },
  death_monster: { files: numbered('death-monster', 5), gain: 1 },
  win: { files: ['win.wav'], gain: 0.8 },
  lose: { files: ['lose.wav'], gain: 0.8 }
};
