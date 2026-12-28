import { expect, it } from 'vitest';
import { cueFor } from '../../../src/audio/cueFor';
import type { Cue } from '../../../src/audio/manifest';
import type { EffectStep } from '../../../src/map/effects/types';

const AT: [number, number] = [1, 1];
const MS = 100;

const CASES: [string, EffectStep, Cue | null][] = [
  [
    'lunge',
    {
      kind: 'lunge',
      actor: 'a',
      at: AT,
      toward: AT,
      crit: false,
      durationMs: MS
    },
    'melee'
  ],
  [
    'shoot',
    { kind: 'shoot', actor: 'a', at: AT, toward: AT, durationMs: MS },
    'bow'
  ],
  [
    'dodge',
    { kind: 'dodge', target: 'a', at: AT, awayFrom: AT, durationMs: MS },
    'miss'
  ],
  [
    'teleport',
    { kind: 'teleport', actor: 'a', from: AT, to: AT, durationMs: MS },
    'teleport'
  ],
  [
    'spell',
    {
      kind: 'spell',
      caster: 'a',
      at: AT,
      targets: [],
      color: 0,
      durationMs: MS
    },
    'spell'
  ],
  [
    'male damage blink',
    {
      kind: 'blink',
      target: 'a',
      at: AT,
      color: 0,
      voice: 'male',
      durationMs: MS
    },
    'pain_male'
  ],
  [
    'monster damage blink',
    {
      kind: 'blink',
      target: 'a',
      at: AT,
      color: 0,
      voice: 'monster',
      durationMs: MS
    },
    'pain_monster'
  ],
  [
    'heal blink',
    {
      kind: 'blink',
      target: 'a',
      at: AT,
      color: 0,
      voice: null,
      durationMs: MS
    },
    'heal'
  ],
  [
    'male fade',
    { kind: 'fade', target: 'a', at: AT, voice: 'male', durationMs: MS },
    'death_male'
  ],
  [
    'monster fade',
    { kind: 'fade', target: 'a', at: AT, voice: 'monster', durationMs: MS },
    'death_monster'
  ],
  [
    'silent lunge',
    {
      kind: 'lunge',
      actor: 'a',
      at: AT,
      toward: AT,
      crit: false,
      silent: true,
      durationMs: MS
    },
    null
  ],
  [
    'silent shoot',
    {
      kind: 'shoot',
      actor: 'a',
      at: AT,
      toward: AT,
      silent: true,
      durationMs: MS
    },
    null
  ],
  ['cue', { kind: 'cue', cue: 'win', durationMs: 0 }, 'win'],
  ['slide', { kind: 'slide', actor: 'a', path: [AT, AT], durationMs: MS }, null]
];

it.each(CASES)('cueFor_maps_%s', (_name, step, expected) => {
  expect(cueFor(step)).toBe(expected);
});
