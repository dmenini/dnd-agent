import { expect, it } from 'vitest';
import { EffectPlayer } from '../../../src/map/effects/player';
import type {
  Cell,
  EffectGroup,
  EffectStep
} from '../../../src/map/effects/types';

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
        { kind: 'fade', target: 'orc', at: [1, 0], durationMs: 100 }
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
