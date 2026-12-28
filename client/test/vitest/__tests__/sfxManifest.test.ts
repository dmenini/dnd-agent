import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { CUES, SFX_BASE } from '../../../src/audio/manifest';

const SFX_DIR = join(process.cwd(), 'public', 'sfx') + '/';
const credits = readFileSync(`${SFX_DIR}CREDITS.md`, 'utf8');

const PACK_TITLES = [
  '3 Heal Spells',
  'Spell 3',
  'Teleport Spell',
  '3 Melee sounds',
  '7 male pain voices',
  '15 monster grunt/pain/death sounds',
  '2 male death voices',
  'Win Sound #2',
  'Battle Sound Effects',
  'Doh!',
  'RPG Sound Pack'
];

const entries = Object.entries(CUES);

describe('sound manifest', () => {
  it.each(entries)('cue %s has files and a positive gain', (_cue, spec) => {
    expect(spec.files.length).toBeGreaterThan(0);
    expect(spec.gain).toBeGreaterThan(0);
  });

  it.each(entries.flatMap(([, spec]) => spec.files))(
    'file %s exists',
    (file) => {
      expect(existsSync(`${SFX_DIR}${file}`)).toBe(true);
    }
  );

  it.each(PACK_TITLES)('credits mention the pack %s', (title) => {
    expect(credits).toContain(title);
  });

  it('serves the files from /sfx/', () => {
    expect(SFX_BASE).toBe('/sfx/');
  });
});
