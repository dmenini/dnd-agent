import { expect, it } from 'vitest';
import { NEUTRAL_COLOR } from '../../../src/map/effects/palette';
import { sampleStep } from '../../../src/map/effects/sampler';
import type { Cell, EffectStep, Mark } from '../../../src/map/effects/types';

function marksOf<Kind extends Mark['kind']>(
  marks: Mark[],
  kind: Kind
): Extract<Mark, { kind: Kind }>[] {
  return marks.filter(
    (mark): mark is Extract<Mark, { kind: Kind }> => mark.kind === kind
  );
}

it('sampleStep_slide_moves_along_the_path_and_ends_on_the_last_cell', () => {
  const path: Cell[] = [
    [0, 0],
    [1, 0],
    [2, 0]
  ];
  const step: EffectStep = {
    kind: 'slide',
    actor: 'aria',
    path,
    durationMs: 300
  };

  const start = sampleStep(step, 0);
  expect(start.poses.aria).toMatchObject({ x: 0, y: 0, alpha: 1 });
  expect(marksOf(start.marks, 'trail')[0].segments).toEqual([]);
  expect(marksOf(start.marks, 'trail')[0].alpha).toBeCloseTo(0.3);

  const middle = sampleStep(step, 0.25);
  expect(middle.poses.aria.x).toBeCloseTo(0.5);
  expect(middle.poses.aria.y).toBe(0);

  const half = sampleStep(step, 0.5);
  expect(half.poses.aria.x).toBeCloseTo(1);
  expect(marksOf(half.marks, 'trail')[0].segments).toEqual([[[0, 0]]]);
  expect(marksOf(half.marks, 'trail')[0].alpha).toBeCloseTo(0.15);

  const end = sampleStep(step, 1);
  expect(end.poses.aria).toMatchObject({ x: 2, y: 0, alpha: 1 });
  expect(marksOf(end.marks, 'trail')[0].segments).toEqual([
    [
      [0, 0],
      [1, 0]
    ]
  ]);
  expect(marksOf(end.marks, 'trail')[0].alpha).toBe(0);
});

it('sampleStep_clamps_progress_to_the_unit_range', () => {
  const step: EffectStep = {
    kind: 'slide',
    actor: 'aria',
    path: [
      [0, 0],
      [4, 0]
    ],
    durationMs: 100
  };
  expect(sampleStep(step, -3).poses.aria.x).toBe(0);
  expect(sampleStep(step, 7).poses.aria.x).toBe(4);
});

it('sampleStep_slide_jumps_across_a_gap_and_draws_no_trail_there', () => {
  const step: EffectStep = {
    kind: 'slide',
    actor: 'aria',
    path: [
      [0, 0],
      [1, 0],
      [5, 5],
      [6, 5]
    ],
    durationMs: 300
  };
  // t = 1.5 sits in the gap between [1,0] and [5,5]: no tween across it.
  const inGap = sampleStep(step, 0.5);
  expect([0, 1, 5]).toContain(inGap.poses.aria.x);
  expect([0, 5]).toContain(inGap.poses.aria.y);

  const end = sampleStep(step, 1);
  expect(end.poses.aria).toMatchObject({ x: 6, y: 5 });
  expect(marksOf(end.marks, 'trail')[0].segments).toEqual([
    [
      [0, 0],
      [1, 0]
    ],
    [[5, 5]]
  ]);
});

it('sampleStep_teleport_flashes_at_the_start_then_jumps_and_flashes_at_the_end', () => {
  const step: EffectStep = {
    kind: 'teleport',
    actor: 'aria',
    from: [1, 1],
    to: [6, 4],
    durationMs: 400
  };

  const before = sampleStep(step, 0.1);
  expect(before.poses.aria).toMatchObject({ x: 1, y: 1 });
  const beforeFlash = marksOf(before.marks, 'flash');
  expect(beforeFlash).toHaveLength(1);
  expect(beforeFlash[0].cell).toEqual([1, 1]);
  expect(beforeFlash[0].color).toBe(NEUTRAL_COLOR);
  expect(beforeFlash[0].alpha).toBeCloseTo(0.8);

  const after = sampleStep(step, 0.75);
  expect(after.poses.aria).toMatchObject({ x: 6, y: 4 });
  const afterFlash = marksOf(after.marks, 'flash');
  expect(afterFlash).toHaveLength(1);
  expect(afterFlash[0].cell).toEqual([6, 4]);
  expect(afterFlash[0].alpha).toBeCloseTo(0.5);

  expect(sampleStep(step, 1).poses.aria).toMatchObject({ x: 6, y: 4 });
});

it('sampleStep_lunge_pulls_back_then_goes_toward_the_target_then_returns', () => {
  const normal: EffectStep = {
    kind: 'lunge',
    actor: 'aria',
    at: [2, 2],
    toward: [5, 2],
    crit: false,
    durationMs: 300
  };
  const crit: EffectStep = { ...normal, crit: true } as EffectStep;

  expect(sampleStep(normal, 0).poses.aria).toMatchObject({ x: 2, y: 2 });
  const pulledBack = sampleStep(normal, 0.3).poses.aria;
  expect(pulledBack.x).toBeCloseTo(1.8);
  expect(pulledBack.y).toBeCloseTo(2);
  const peak = sampleStep(normal, 0.5).poses.aria;
  expect(peak.x).toBeCloseTo(2.5);
  expect(peak.y).toBeCloseTo(2);
  const critPeak = sampleStep(crit, 0.5).poses.aria;
  expect(critPeak.x).toBeCloseTo(2.8);
  expect(critPeak.x).toBeGreaterThan(peak.x);
  const end = sampleStep(normal, 1).poses.aria;
  expect(end.x).toBeCloseTo(2);
  expect(end.y).toBeCloseTo(2);
});

it('sampleStep_lunge_goes_diagonally_toward_a_diagonal_target', () => {
  const step: EffectStep = {
    kind: 'lunge',
    actor: 'aria',
    at: [0, 0],
    toward: [3, 3],
    crit: false,
    durationMs: 300
  };
  const peak = sampleStep(step, 0.5).poses.aria;
  expect(peak.x).toBeCloseTo(0.5 / Math.SQRT2);
  expect(peak.y).toBeCloseTo(0.5 / Math.SQRT2);
});

it('sampleStep_shoot_shakes_in_place_and_draws_a_bolt', () => {
  const step: EffectStep = {
    kind: 'shoot',
    actor: 'aria',
    at: [1, 1],
    toward: [6, 1],
    durationMs: 300
  };

  expect(sampleStep(step, 0).poses.aria).toMatchObject({ x: 1, y: 1 });
  const shaking = sampleStep(step, 0.0625).poses.aria;
  expect(shaking.x).not.toBe(1);
  expect(Math.abs(shaking.x - 1)).toBeLessThanOrEqual(0.1);
  expect(shaking.y).toBe(1);
  expect(sampleStep(step, 1).poses.aria.x).toBeCloseTo(1);

  const bolts = marksOf(sampleStep(step, 0.25).marks, 'bolt');
  expect(bolts).toHaveLength(1);
  expect(bolts[0]).toMatchObject({
    from: [1, 1],
    to: [6, 1],
    color: NEUTRAL_COLOR
  });
  expect(bolts[0].alpha).toBeCloseTo(0.75);
  expect(marksOf(sampleStep(step, 1).marks, 'bolt')[0].alpha).toBe(0);
});

it('sampleStep_dodge_moves_sideways_and_returns', () => {
  const step: EffectStep = {
    kind: 'dodge',
    target: 'orc',
    at: [4, 4],
    awayFrom: [3, 4],
    durationMs: 300
  };

  expect(sampleStep(step, 0).poses.orc).toMatchObject({ x: 4, y: 4 });
  const side = sampleStep(step, 0.5).poses.orc;
  expect(side.x).toBeCloseTo(4);
  expect(Math.abs(side.y - 4)).toBeCloseTo(0.35);
  const end = sampleStep(step, 1).poses.orc;
  expect(end.x).toBeCloseTo(4);
  expect(end.y).toBeCloseTo(4);
});

it('sampleStep_blink_flashes_the_cell_in_the_step_colour_three_times', () => {
  const step: EffectStep = {
    kind: 'blink',
    target: 'orc',
    at: [2, 3],
    color: 0xff0000,
    voice: 'monster',
    durationMs: 600
  };

  const alphas = [0.05, 0.25, 0.4, 0.55, 0.7, 0.9].map((progress) => {
    const frame = sampleStep(step, progress);
    expect(frame.poses.orc).toMatchObject({ x: 2, y: 3, alpha: 1 });
    const flash = marksOf(frame.marks, 'flash')[0];
    expect(flash).toMatchObject({ cell: [2, 3], color: 0xff0000 });
    return flash.alpha;
  });
  expect(alphas).toEqual([1, 0, 1, 0, 1, 0]);
  expect(marksOf(sampleStep(step, 1).marks, 'flash')[0].alpha).toBe(0);
});

it('sampleStep_spell_flashes_target_cells_and_draws_a_bolt_from_the_caster', () => {
  const step: EffectStep = {
    kind: 'spell',
    caster: 'mage',
    at: [0, 0],
    targets: [
      [4, 0],
      [5, 1]
    ],
    color: 0x00ff00,
    durationMs: 500
  };

  const early = sampleStep(step, 0.25);
  expect(early.poses.mage).toMatchObject({ x: 0, y: 0, alpha: 1 });
  const bolts = marksOf(early.marks, 'bolt');
  expect(bolts.map((bolt) => bolt.to)).toEqual([
    [4, 0],
    [5, 1]
  ]);
  expect(
    bolts.every(
      (bolt) =>
        bolt.from[0] === 0 && bolt.from[1] === 0 && bolt.color === 0x00ff00
    )
  ).toBe(true);
  expect(bolts[0].alpha).toBeCloseTo(0.5);
  expect(
    marksOf(early.marks, 'flash').every((flash) => flash.alpha === 0)
  ).toBe(true);

  const landed = sampleStep(step, 0.5);
  const flashes = marksOf(landed.marks, 'flash');
  expect(flashes.map((flash) => flash.cell)).toEqual([
    [4, 0],
    [5, 1]
  ]);
  expect(
    flashes.every((flash) => flash.color === 0x00ff00 && flash.alpha === 1)
  ).toBe(true);
  expect(marksOf(landed.marks, 'bolt').every((bolt) => bolt.alpha === 0)).toBe(
    true
  );

  const end = sampleStep(step, 1);
  expect(marksOf(end.marks, 'flash').every((flash) => flash.alpha === 0)).toBe(
    true
  );
});

it('sampleStep_fade_drops_alpha_to_zero', () => {
  const step: EffectStep = {
    kind: 'fade',
    target: 'orc',
    at: [3, 3],
    voice: 'monster',
    durationMs: 400
  };
  expect(sampleStep(step, 0).poses.orc).toMatchObject({ x: 3, y: 3, alpha: 1 });
  expect(sampleStep(step, 0.25).poses.orc.alpha).toBeCloseTo(0.75);
  expect(sampleStep(step, 1).poses.orc.alpha).toBe(0);
  expect(sampleStep(step, 1).marks).toEqual([]);
});

it('sampleStep_slide_trail_never_covers_the_cell_of_the_mover', () => {
  const step: EffectStep = {
    kind: 'slide',
    actor: 'aria',
    path: [
      [0, 0],
      [1, 0],
      [2, 0]
    ],
    durationMs: 300
  };
  [0, 0.25, 0.5, 0.75, 1].forEach((progress) => {
    const frame = sampleStep(step, progress);
    const mover = frame.poses.aria;
    const trail = marksOf(frame.marks, 'trail')[0];
    expect(trail.alpha).toBeLessThanOrEqual(0.3);
    trail.segments.flat().forEach(([x]) => expect(x).toBeLessThan(mover.x));
  });
});

it('sampleStep_spell_without_targets_flashes_the_caster_cell_in_the_step_colour', () => {
  const step: EffectStep = {
    kind: 'spell',
    caster: 'mage',
    at: [2, 3],
    targets: [],
    color: 0x00ff00,
    durationMs: 500
  };
  const flashes = marksOf(sampleStep(step, 0.25).marks, 'flash');
  expect(flashes).toHaveLength(1);
  expect(flashes[0].cell).toEqual([2, 3]);
  expect(flashes[0].color).toBe(0x00ff00);
  expect(flashes[0].alpha).toBeGreaterThan(0);
});

it('sampleStep_cue_samples_to_an_empty_frame', () => {
  const step: EffectStep = { kind: 'cue', cue: 'win', durationMs: 0 };
  expect(sampleStep(step, 0.5)).toEqual({ poses: {}, marks: [] });
});

it('sampleStep_beat_samples_to_an_empty_frame', () => {
  const step: EffectStep = { kind: 'beat', durationMs: 600 };
  expect(sampleStep(step, 0.5)).toEqual({ poses: {}, marks: [] });
});
