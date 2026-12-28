import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';
import { CUES } from '../../../src/audio/manifest';

const SFX_DIR = join(process.cwd(), 'public', 'sfx');
const CREDITS_FILE = 'CREDITS.md';

/** Credited file names from the backticks in the credits table; `*` stands for any text. */
function creditedPatterns(): RegExp[] {
  const credits = readFileSync(join(SFX_DIR, CREDITS_FILE), 'utf8');
  return [...credits.matchAll(/`([^`]+\.wav)`/g)].map(
    (match) => new RegExp(`^${match[1]!.replace(/\*/g, '.*')}$`)
  );
}

it.each(Object.values(CUES).flatMap((spec) => spec.files))(
  'cue file %s exists',
  (file) => {
    expect(existsSync(join(SFX_DIR, file))).toBe(true);
  }
);

it.each(readdirSync(SFX_DIR).filter((file) => file !== CREDITS_FILE))(
  'sound file %s is credited',
  (file) => {
    expect(creditedPatterns().some((pattern) => pattern.test(file))).toBe(true);
  }
);

it('every sound file belongs to a cue', () => {
  const used = new Set(Object.values(CUES).flatMap((spec) => spec.files));
  const unused = readdirSync(SFX_DIR).filter(
    (file) => file !== CREDITS_FILE && !used.has(file)
  );
  expect(unused).toEqual([]);
});
