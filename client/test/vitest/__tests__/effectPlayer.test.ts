import { expect, it } from 'vitest';
import { planGroup } from '../../../src/map/effects/planner';
import { EffectPlayer } from '../../../src/map/effects/player';
import type {
  Cell,
  EffectGroup,
  EffectStep
} from '../../../src/map/effects/types';
import { makeCreature, makeFoe, makeView } from '../factories';

const GHOST = { id: 'orc' } as never;

function slide(actor: string, path: Cell[], durationMs = 100): EffectStep {
  return { kind: 'slide', actor, path, durationMs };
}

function group(
  steps: EffectStep[],
  starts: EffectGroup['starts'] = {}
): EffectGroup {
  return { steps, starts };
}

it('EffectPlayer_plays_steps_in_order_without_overlap', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide('aria', [
          [0, 0],
          [1, 0],
          [2, 0]
        ]),
        slide('bram', [
          [0, 5],
          [0, 6],
          [0, 7]
        ])
      ],
      { aria: { cell: [0, 0] }, bram: { cell: [0, 5] } }
    )
  );
  const first = player.tick(50)!;
  expect(first.poses.aria.x).toBeCloseTo(1);
  expect(first.poses.bram).toMatchObject({ x: 0, y: 5, alpha: 1 });
  const second = player.tick(100)!;
  expect(second.poses.aria).toBeUndefined();
  expect(second.poses.bram.y).toBeCloseTo(6);
});

it('EffectPlayer_moves_to_the_next_group_when_one_ends', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide('aria', [
          [0, 0],
          [1, 0]
        ])
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  player.enqueue(
    group(
      [
        slide('bram', [
          [0, 3],
          [0, 4]
        ])
      ],
      { bram: { cell: [0, 3] } }
    )
  );
  expect(player.tick(100)!.poses.aria).toBeUndefined();
  const frame = player.tick(50)!;
  expect(frame.poses.bram.y).toBeCloseTo(3.5);
  expect(player.busy).toBe(true);
});

it('EffectPlayer_holds_a_creature_at_its_start_cell_until_its_slide_plays', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        {
          kind: 'lunge',
          actor: 'x',
          at: [5, 5],
          toward: [6, 5],
          crit: false,
          durationMs: 100
        },
        slide('aria', [
          [1, 1],
          [2, 1],
          [3, 1]
        ])
      ],
      { aria: { cell: [1, 1], token: GHOST } }
    )
  );
  const frame = player.tick(50)!;
  expect(frame.poses.aria).toEqual({ x: 1, y: 1, alpha: 1, token: GHOST });
  const sliding = player.tick(100)!;
  expect(sliding.poses.aria.x).toBeCloseTo(2);
  expect(sliding.poses.aria.token).toBe(GHOST);
});

it('EffectPlayer_keeps_the_pin_between_two_slides_of_one_creature_and_drops_it_after_the_last', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide('aria', [
          [0, 0],
          [1, 0]
        ]),
        {
          kind: 'lunge',
          actor: 'x',
          at: [5, 5],
          toward: [6, 5],
          crit: false,
          durationMs: 100
        },
        slide('aria', [
          [1, 0],
          [1, 1],
          [1, 2]
        ])
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  player.tick(100);
  const between = player.tick(50)!;
  expect(between.poses.aria).toMatchObject({ x: 1, y: 0, alpha: 1 });
  const last = player.tick(100)!;
  expect(last.poses.aria.y).toBeCloseTo(1);
  expect(player.tick(100)).toEqual({ poses: {}, marks: [] });
});

it('EffectPlayer_keeps_a_dying_foe_pinned_until_its_fade_ends', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        {
          kind: 'lunge',
          actor: 'aria',
          at: [0, 0],
          toward: [1, 0],
          crit: false,
          durationMs: 100
        },
        {
          kind: 'fade',
          target: 'orc',
          at: [1, 0],
          voice: 'monster',
          durationMs: 100
        }
      ],
      { orc: { cell: [1, 0], token: GHOST } }
    )
  );
  expect(player.tick(50)!.poses.orc).toEqual({
    x: 1,
    y: 0,
    alpha: 1,
    token: GHOST
  });
  const fading = player.tick(100)!;
  expect(fading.poses.orc.alpha).toBeCloseTo(0.5);
  expect(fading.poses.orc.token).toBe(GHOST);
  expect(player.tick(50)).toEqual({ poses: {}, marks: [] });
});

it('EffectPlayer_returns_one_empty_frame_then_null_when_idle', () => {
  const player = new EffectPlayer();
  expect(player.tick(16)).toBeNull();
  player.enqueue(
    group(
      [
        slide('aria', [
          [0, 0],
          [1, 0]
        ])
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  expect(player.busy).toBe(true);
  player.tick(50);
  expect(player.tick(500)).toEqual({ poses: {}, marks: [] });
  expect(player.busy).toBe(false);
  expect(player.tick(16)).toBeNull();
});

it('EffectPlayer_skip_clears_queue_and_pins', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide('aria', [
          [0, 0],
          [1, 0]
        ])
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  player.tick(10);
  player.skip();
  expect(player.busy).toBe(false);
  expect(player.tick(16)).toEqual({ poses: {}, marks: [] });
  expect(player.tick(16)).toBeNull();
});

it('EffectPlayer_speeds_up_when_more_than_1500_ms_is_queued', () => {
  const player = new EffectPlayer();
  const steps = [
    slide(
      'aria',
      [
        [0, 0],
        [1, 0]
      ],
      6000
    )
  ];
  player.enqueue(group(steps, { aria: { cell: [0, 0] } }));
  // remaining 6000 -> factor min(4, 4) = 4: 100 ms real = 400 ms played
  expect(player.tick(100)!.poses.aria.x).toBeCloseTo(400 / 6000);
  const slow = new EffectPlayer();
  slow.enqueue(
    group(
      [
        slide(
          'aria',
          [
            [0, 0],
            [1, 0]
          ],
          1000
        )
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  expect(slow.tick(100)!.poses.aria.x).toBeCloseTo(0.1);
  const mid = new EffectPlayer();
  mid.enqueue(
    group(
      [
        slide(
          'aria',
          [
            [0, 0],
            [1, 0]
          ],
          3000
        )
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  // factor 3000/1500 = 2
  expect(mid.tick(100)!.poses.aria.x).toBeCloseTo(200 / 3000);
});

it('EffectPlayer_crosses_several_steps_and_zero_durations_without_NaN', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide(
          'aria',
          [
            [0, 0],
            [1, 0]
          ],
          0
        ),
        slide(
          'bram',
          [
            [0, 0],
            [0, 1]
          ],
          100
        ),
        slide(
          'aria',
          [
            [1, 0],
            [2, 0]
          ],
          100
        )
      ],
      { aria: { cell: [0, 0] }, bram: { cell: [0, 0] } }
    )
  );
  const frame = player.tick(150)!;
  expect(frame.poses.aria.x).toBeCloseTo(1.5);
  expect(frame.poses.bram).toBeUndefined();
});

function lunge(actor: string, at: Cell, toward: Cell): EffectStep {
  return { kind: 'lunge', actor, at, toward, crit: false, durationMs: 100 };
}

it('EffectPlayer_keeps_a_pin_across_groups_enqueued_separately', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide('aria', [
          [0, 0],
          [1, 0]
        ])
      ],
      { aria: { cell: [0, 0] } }
    )
  );
  player.enqueue(
    group(
      [
        lunge('x', [5, 5], [6, 5]),
        slide('aria', [
          [1, 0],
          [2, 0]
        ])
      ],
      { aria: { cell: [1, 0] } }
    )
  );
  // First slide runs from A (0,0) to B (1,0).
  expect(player.tick(50)!.poses.aria.x).toBeCloseTo(0.5);
  // Between the slides (during the lunge) the creature rests on B.
  expect(player.tick(100)!.poses.aria).toMatchObject({ x: 1, y: 0 });
  expect(player.tick(30)!.poses.aria).toMatchObject({ x: 1, y: 0 });
  // Second slide B -> C.
  expect(player.tick(50)!.poses.aria.x).toBeCloseTo(1.3);
  // No pin after the last slide.
  expect(player.tick(100)).toEqual({ poses: {}, marks: [] });
});

it('EffectPlayer_plays_a_chain_of_planned_groups_like_a_real_npc_turn', () => {
  const heroView = (foePosition: [number, number]) =>
    makeView({
      creatures: [
        makeCreature({ id: 'aria', position: [0, 1] }),
        makeFoe({ id: 'wolf_1', position: foePosition })
      ]
    });
  const reduced = { reducedMotion: false };
  const first = planGroup(
    [{ type: 'moved', actor: 'wolf_1', path: [[2, 1]], feet: 5 } as never],
    heroView([1, 1]),
    reduced
  )!;
  const second = planGroup(
    [
      {
        type: 'attack_rolled',
        actor: 'wolf_1',
        target: 'aria',
        hit: true,
        crit: false
      } as never
    ],
    heroView([2, 1]),
    reduced
  )!;
  const third = planGroup(
    [{ type: 'moved', actor: 'wolf_1', path: [[3, 1]], feet: 5 } as never],
    heroView([2, 1]),
    reduced
  )!;
  const player = new EffectPlayer();
  [first, second, third].forEach((planned) => player.enqueue(planned));

  const slideMs = first.steps[0].durationMs;
  const attackMs = second.steps.reduce((sum, step) => sum + step.durationMs, 0);
  // Start of the first slide: on A.
  expect(player.tick(1)!.poses.wolf_1.x).toBeCloseTo(1, 1);
  // Mid first slide: between A and B.
  const midFirst = player.tick(slideMs / 2 - 1)!.poses.wolf_1.x;
  expect(midFirst).toBeGreaterThan(1);
  expect(midFirst).toBeLessThan(2);
  // During the attack it stays near B (the lunge pulls it a little toward the hero).
  const duringAttack = player.tick(slideMs / 2 + attackMs / 2)!.poses.wolf_1;
  expect(duringAttack.x).toBeGreaterThan(1.2);
  expect(duringAttack.x).toBeLessThan(2.2);
  // Mid last slide: between B and C.
  const midLast = player.tick(attackMs / 2 + slideMs / 2)!.poses.wolf_1.x;
  expect(midLast).toBeGreaterThan(2);
  expect(midLast).toBeLessThan(3);
  // Finished: one empty frame, no pin left.
  expect(player.tick(slideMs)).toEqual({ poses: {}, marks: [] });
  expect(player.tick(16)).toBeNull();
});

it('EffectPlayer_runs_at_the_speed_cap_at_first_and_at_normal_speed_when_drained', () => {
  const steps = Array.from({ length: 20 }, () =>
    slide(
      'aria',
      [
        [0, 0],
        [1, 0]
      ],
      500
    )
  );
  const player = new EffectPlayer();
  player.enqueue(group(steps, { aria: { cell: [0, 0] } }));
  // 10000 ms queued: 4x cap, so 100 ms real plays 400 ms of a 500 ms step.
  expect(player.tick(100)!.poses.aria.x).toBeCloseTo(0.8);

  const draining = new EffectPlayer();
  draining.enqueue(group(steps, { aria: { cell: [0, 0] } }));
  // 2125 ms at 4x plays 8500 ms and leaves 1500 ms, which is the 1x threshold.
  draining.tick(2125);
  expect(draining.tick(100)!.poses.aria.x).toBeCloseTo(0.2);
});

it('EffectPlayer_takes_a_token_from_a_later_start_when_the_pin_has_none', () => {
  const player = new EffectPlayer();
  player.enqueue(
    group(
      [
        slide('wolf', [
          [3, 0],
          [3, 1]
        ])
      ],
      { wolf: { cell: [3, 0] } }
    )
  );
  player.enqueue(
    group(
      [
        slide('wolf', [
          [3, 1],
          [3, 2]
        ])
      ],
      { wolf: { cell: [3, 1], token: GHOST } }
    )
  );
  expect(player.tick(50)!.poses.wolf.token).toBe(GHOST);
  expect(player.tick(100)!.poses.wolf.token).toBe(GHOST);
});

function cue(name: 'win' | 'lose', durationMs = 0): EffectStep {
  return { kind: 'cue', cue: name, durationMs };
}

it('EffectPlayer_reports_each_step_start_once_in_order', () => {
  const started: EffectStep[] = [];
  const player = new EffectPlayer({
    onStepStart: (step) => started.push(step)
  });
  const first = slide('aria', [
    [0, 0],
    [1, 0]
  ]);
  const second = slide('bram', [
    [0, 5],
    [0, 6]
  ]);
  player.enqueue(
    group([first, second], { aria: { cell: [0, 0] }, bram: { cell: [0, 5] } })
  );
  player.tick(10);
  player.tick(10);
  expect(started).toEqual([first]);
  player.tick(100);
  player.tick(10);
  expect(started).toEqual([first, second]);
});

it('EffectPlayer_reports_steps_that_start_and_end_in_one_tick', () => {
  const started: EffectStep[] = [];
  const player = new EffectPlayer({
    onStepStart: (step) => started.push(step)
  });
  const steps = [cue('win', 50), cue('lose', 50), cue('win', 50)];
  player.enqueue(group(steps));
  player.tick(1000);
  expect(started).toEqual(steps);
  expect(player.busy).toBe(false);
});

it('EffectPlayer_reports_a_zero_length_cue_and_consumes_it', () => {
  const started: EffectStep[] = [];
  const player = new EffectPlayer({
    onStepStart: (step) => started.push(step)
  });
  const only = cue('win');
  player.enqueue(group([only]));
  player.tick(16);
  expect(started).toEqual([only]);
  expect(player.busy).toBe(false);
});

it('EffectPlayer_skip_calls_on_skip_and_drops_the_unstarted_steps', () => {
  const started: EffectStep[] = [];
  let skipped = 0;
  const player = new EffectPlayer({
    onStepStart: (step) => started.push(step),
    onSkip: () => (skipped += 1)
  });
  player.enqueue(group([cue('win', 100), cue('lose', 100)]));
  player.tick(10);
  player.skip();
  player.tick(1000);
  expect(skipped).toBe(1);
  expect(started).toHaveLength(1);
});
