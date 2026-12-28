import { expect, it } from 'vitest';
import {
  DAMAGE_BLINK_COLOR,
  HEAL_COLOR,
  NEUTRAL_COLOR,
  damageColor
} from '../../../src/map/effects/palette';
import { planGroup } from '../../../src/map/effects/planner';
import type { PartyView, ServerMessage } from '../../../src/protocol/protocol';
import { makeCreature, makeFoe, makeView } from '../factories';

type GameEvent = Extract<ServerMessage, { type: 'events' }>['events'][number];

const NORMAL = { reducedMotion: false };
const REDUCED = { reducedMotion: true };

function view(): PartyView {
  return makeView({
    creatures: [
      makeCreature({ id: 'aria', position: [0, 1] }),
      makeFoe({ id: 'wolf_1', position: [1, 1] })
    ]
  });
}

function attack(actor: string, target: string, hit: boolean): GameEvent {
  return {
    type: 'attack_rolled',
    actor,
    target,
    hit,
    crit: false
  } as unknown as GameEvent;
}

function damage(target: string, damageType = 'slashing'): GameEvent {
  return {
    type: 'damage_dealt',
    target,
    damage_type: damageType,
    amount: 3
  } as unknown as GameEvent;
}

function moved(actor: string, path: [number, number][]): GameEvent {
  return { type: 'moved', actor, path, feet: 5 } as unknown as GameEvent;
}

function kinds(events: GameEvent[], options = NORMAL, before = view()) {
  return planGroup(events, before, options)?.steps.map((step) => step.kind);
}

it('planGroup_turns_moved_into_a_slide_starting_at_the_old_cell', () => {
  const group = planGroup(
    [
      moved('aria', [
        [0, 2],
        [1, 2]
      ])
    ],
    view(),
    NORMAL
  )!;
  expect(group.steps).toEqual([
    {
      kind: 'slide',
      actor: 'aria',
      path: [
        [0, 1],
        [0, 2],
        [1, 2]
      ],
      durationMs: 120
    }
  ]);
  expect(group.starts['aria']!.cell).toEqual([0, 1]);
  expect(group.starts['aria']!.token?.id).toBe('aria');
});

it('planGroup_turns_a_melee_hit_into_lunge_then_blink_in_event_order', () => {
  const group = planGroup(
    [attack('aria', 'wolf_1', true), damage('wolf_1')],
    view(),
    NORMAL
  )!;
  expect(group.steps).toEqual([
    {
      kind: 'lunge',
      actor: 'aria',
      at: [0, 1],
      toward: [1, 1],
      crit: false,
      durationMs: 220
    },
    {
      kind: 'blink',
      target: 'wolf_1',
      at: [1, 1],
      color: DAMAGE_BLINK_COLOR,
      voice: 'monster',
      durationMs: 300
    }
  ]);
});

it('planGroup_turns_a_miss_into_lunge_then_dodge', () => {
  expect(kinds([attack('aria', 'wolf_1', false)])).toEqual(['lunge', 'dodge']);
  const dodge = planGroup([attack('aria', 'wolf_1', false)], view(), NORMAL)!
    .steps[1];
  expect(dodge).toEqual({
    kind: 'dodge',
    target: 'wolf_1',
    at: [1, 1],
    awayFrom: [0, 1],
    durationMs: 160
  });
});

it('planGroup_uses_shoot_for_an_attack_more_than_two_cells_away', () => {
  const far = makeView({
    creatures: [
      makeCreature({ id: 'aria', position: [0, 0] }),
      makeFoe({ id: 'wolf_1', position: [3, 1] }),
      makeFoe({ id: 'wolf_2', position: [2, 1] })
    ]
  });
  expect(kinds([attack('aria', 'wolf_1', true)], NORMAL, far)).toEqual([
    'shoot'
  ]);
  expect(kinds([attack('aria', 'wolf_2', true)], NORMAL, far)).toEqual([
    'lunge'
  ]);
});

function cast(actor = 'aria'): GameEvent {
  return {
    type: 'spell_cast',
    actor,
    spell: 'x',
    slot: 1
  } as unknown as GameEvent;
}

it('planGroup_colours_a_spell_from_damage_type_of_the_same_group', () => {
  const group = planGroup([cast(), damage('wolf_1', 'fire')], view(), NORMAL)!;
  expect(group.steps[0]).toEqual({
    kind: 'spell',
    caster: 'aria',
    at: [0, 1],
    targets: [[1, 1]],
    color: damageColor('fire'),
    durationMs: 260
  });
});

it('planGroup_uses_yellow_for_healed', () => {
  const healed = {
    type: 'healed',
    target: 'aria',
    amount: 4
  } as unknown as GameEvent;
  const step = planGroup([cast(), healed], view(), NORMAL)!.steps[0]!;
  expect(step).toMatchObject({
    kind: 'spell',
    color: HEAL_COLOR,
    targets: [[0, 1]]
  });
});

it('planGroup_uses_condition_added_targets_as_spell_targets', () => {
  const added = {
    type: 'condition_added',
    target: 'wolf_1',
    condition: 'x'
  } as unknown as GameEvent;
  const step = planGroup([cast(), added], view(), NORMAL)!.steps[0]!;
  expect(step).toMatchObject({ kind: 'spell', targets: [[1, 1]] });
});

it('planGroup_falls_back_to_neutral_without_damage_heal_or_condition', () => {
  const step = planGroup([cast()], view(), NORMAL)!.steps[0]!;
  expect(step).toMatchObject({
    kind: 'spell',
    color: NEUTRAL_COLOR,
    targets: []
  });
});

function downed(target: string, dead: boolean): GameEvent {
  return { type: 'creature_downed', target, dead } as unknown as GameEvent;
}

it('planGroup_fades_a_foe_that_dies_and_pins_it_with_its_token', () => {
  const group = planGroup([downed('wolf_1', true)], view(), NORMAL)!;
  expect(group.steps).toEqual([
    {
      kind: 'fade',
      target: 'wolf_1',
      at: [1, 1],
      voice: 'monster',
      durationMs: 300
    }
  ]);
  expect(group.starts['wolf_1']!.cell).toEqual([1, 1]);
  expect(group.starts['wolf_1']!.token?.id).toBe('wolf_1');
});

it('planGroup_does_not_fade_a_downed_hero', () => {
  expect(planGroup([downed('aria', false)], view(), NORMAL)).toBeNull();
  expect(kinds([downed('aria', true)])).not.toContain('fade');
});

it('planGroup_pins_a_foe_that_leaves_sight_with_its_old_token', () => {
  const group = planGroup([moved('wolf_1', [[3, 2]])], view(), NORMAL)!;
  expect(group.starts['wolf_1']!.cell).toEqual([1, 1]);
  expect(group.starts['wolf_1']!.token?.id).toBe('wolf_1');
  expect(group.steps[0]).toMatchObject({
    kind: 'slide',
    path: [
      [1, 1],
      [3, 2]
    ]
  });
});

it('planGroup_starts_a_foe_that_enters_sight_at_the_first_path_cell', () => {
  const group = planGroup(
    [
      moved('wolf_9', [
        [3, 0],
        [3, 1]
      ])
    ],
    view(),
    NORMAL
  )!;
  expect(group.starts['wolf_9']).toEqual({ cell: [3, 0] });
  expect(group.steps[0]).toMatchObject({
    kind: 'slide',
    path: [
      [3, 0],
      [3, 1]
    ]
  });
});

it('planGroup_tracks_positions_through_two_moves_of_one_creature', () => {
  const group = planGroup(
    [moved('aria', [[0, 2]]), moved('aria', [[1, 2]])],
    view(),
    NORMAL
  )!;
  expect(group.starts['aria']!.cell).toEqual([0, 1]);
  expect(group.steps[1]).toMatchObject({
    path: [
      [0, 2],
      [1, 2]
    ]
  });
});

it('planGroup_skips_unknown_ids_and_creatures_missing_from_the_old_view', () => {
  expect(
    planGroup(
      [
        attack('unknown', 'wolf_1', true),
        attack('aria', 'ghost', true),
        damage('unknown'),
        damage('ghost'),
        downed('ghost', true)
      ],
      view(),
      NORMAL
    )
  ).toBeNull();
});

it('planGroup_turns_teleported_into_a_teleport_step_and_skips_one_with_a_null_cell', () => {
  const teleported = (
    from: [number, number] | null,
    to: [number, number] | null
  ) =>
    ({
      type: 'teleported',
      actor: 'aria',
      from_cell: from,
      to
    }) as unknown as GameEvent;
  const group = planGroup([teleported([0, 1], [3, 2])], view(), NORMAL)!;
  expect(group.steps).toEqual([
    {
      kind: 'teleport',
      actor: 'aria',
      from: [0, 1],
      to: [3, 2],
      durationMs: 240
    }
  ]);
  expect(group.starts['aria']!.cell).toEqual([0, 1]);
  expect(planGroup([teleported(null, [3, 2])], view(), NORMAL)).toBeNull();
  expect(planGroup([teleported([0, 1], null)], view(), NORMAL)).toBeNull();
});

it('planGroup_drops_the_motion_but_keeps_the_sounds_when_reduced_motion', () => {
  const teleported = {
    type: 'teleported',
    actor: 'aria',
    from_cell: [0, 1],
    to: [3, 2]
  } as unknown as GameEvent;
  const events = [
    moved('aria', [[0, 2]]),
    teleported,
    attack('aria', 'wolf_1', false),
    cast(),
    damage('wolf_1')
  ];
  expect(kinds(events, REDUCED)).toEqual(['cue', 'cue', 'spell', 'blink']);
  expect(planGroup(events, view(), REDUCED)!.starts).toEqual({});
});

it('planGroup_ignores_condition_added_alone', () => {
  const added = {
    type: 'condition_added',
    target: 'wolf_1',
    condition: 'x'
  } as unknown as GameEvent;
  expect(planGroup([added], view(), NORMAL)).toBeNull();
});

it('planGroup_pins_a_foe_that_moves_then_dies_at_the_cell_it_fades_in_under_reduced_motion', () => {
  const events = [moved('wolf_1', [[3, 2]]), downed('wolf_1', true)];
  const reduced = planGroup(events, view(), REDUCED)!;
  expect(reduced.steps).toEqual([
    {
      kind: 'fade',
      target: 'wolf_1',
      at: [3, 2],
      voice: 'monster',
      durationMs: 300
    }
  ]);
  expect(reduced.starts['wolf_1']!.cell).toEqual([3, 2]);

  const normal = planGroup(events, view(), NORMAL)!;
  expect(normal.steps.map((step) => step.kind)).toEqual(['slide', 'fade']);
  expect(normal.starts['wolf_1']!.cell).toEqual([1, 1]);
});

function healed(target: string): GameEvent {
  return { type: 'healed', target, amount: 3 } as unknown as GameEvent;
}

function ended(winner: string | null): GameEvent {
  return {
    type: 'encounter_ended',
    result: winner ? 'victory' : 'disengaged',
    winner,
    round: 2
  } as unknown as GameEvent;
}

function blinkVoice(events: GameEvent[], before = view()) {
  const step = planGroup(events, before, NORMAL)!.steps.find(
    (candidate) => candidate.kind === 'blink'
  );
  return step && 'voice' in step ? step.voice : undefined;
}

it('planGroup_gives_a_damage_blink_on_a_hero_a_male_voice', () => {
  expect(blinkVoice([damage('aria')])).toBe('male');
});

it('planGroup_gives_a_damage_blink_on_a_humanoid_foe_a_male_voice', () => {
  const before = makeView({
    creatures: [
      makeCreature({ id: 'aria', position: [0, 1] }),
      makeFoe({
        id: 'goblin_1',
        kind: 'monster',
        creature_type: 'humanoid',
        position: [1, 1]
      })
    ]
  });
  expect(blinkVoice([damage('goblin_1')], before)).toBe('male');
});

it('planGroup_gives_a_damage_blink_on_a_beast_a_monster_voice', () => {
  expect(blinkVoice([damage('wolf_1')])).toBe('monster');
});

it('planGroup_gives_a_heal_blink_no_voice', () => {
  expect(blinkVoice([healed('aria')])).toBeNull();
});

it('planGroup_adds_a_male_death_cue_after_the_blink_when_a_hero_dies', () => {
  const group = planGroup(
    [damage('aria'), downed('aria', true)],
    view(),
    NORMAL
  )!;
  expect(group.steps.map((step) => step.kind)).toEqual(['blink', 'cue']);
  expect(group.steps[1]).toEqual({
    kind: 'cue',
    cue: 'death_male',
    durationMs: 0
  });
});

it('planGroup_adds_no_death_cue_when_a_hero_is_only_downed', () => {
  expect(planGroup([downed('aria', false)], view(), NORMAL)).toBeNull();
});

it('planGroup_adds_a_win_cue_when_the_hero_party_wins', () => {
  const group = planGroup([ended('heroes')], view(), NORMAL)!;
  expect(group.steps).toEqual([
    { kind: 'beat', durationMs: 600 },
    { kind: 'cue', cue: 'win', durationMs: 0 }
  ]);
});

it('planGroup_adds_a_lose_cue_when_the_foes_win', () => {
  const group = planGroup([ended('wolves')], view(), NORMAL)!;
  expect(group.steps).toEqual([
    { kind: 'beat', durationMs: 600 },
    { kind: 'cue', cue: 'lose', durationMs: 0 }
  ]);
});

it('planGroup_adds_no_cue_when_the_fight_ends_without_a_winner', () => {
  expect(planGroup([ended(null)], view(), NORMAL)).toBeNull();
});

function spellCast(actor: string): GameEvent {
  return {
    type: 'spell_cast',
    actor,
    spell: 'fire_bolt'
  } as unknown as GameEvent;
}

function farView(): PartyView {
  return makeView({
    creatures: [
      makeCreature({ id: 'aria', position: [0, 1] }),
      makeFoe({ id: 'wolf_1', position: [3, 1] })
    ]
  });
}

it('planGroup_marks_a_ranged_spell_attack_silent_so_it_plays_no_bow_sound', () => {
  const group = planGroup(
    [spellCast('aria'), attack('aria', 'wolf_1', true)],
    farView(),
    NORMAL
  )!;
  expect(group.steps[1]).toMatchObject({ kind: 'shoot', silent: true });
});

it('planGroup_does_not_mark_a_ranged_weapon_attack_silent', () => {
  const group = planGroup([attack('aria', 'wolf_1', true)], farView(), NORMAL)!;
  expect(group.steps[0]).not.toHaveProperty('silent');
});

it('planGroup_keeps_the_bow_and_miss_sounds_under_reduced_motion', () => {
  const cues = (events: GameEvent[], before = view()) =>
    planGroup(events, before, REDUCED)?.steps.map((step) =>
      step.kind === 'cue' ? step.cue : step.kind
    );
  expect(cues([attack('aria', 'wolf_1', true)])).toBeUndefined();
  expect(cues([attack('aria', 'wolf_1', false)])).toEqual(['miss']);
  expect(cues([attack('aria', 'wolf_1', true)], farView())).toEqual(['bow']);
  expect(cues([attack('aria', 'wolf_1', false)], farView())).toEqual([
    'bow',
    'miss'
  ]);
});

it('planGroup_keeps_no_weapon_sound_for_a_spell_attack_under_reduced_motion', () => {
  const group = planGroup(
    [spellCast('aria'), attack('aria', 'wolf_1', true)],
    farView(),
    REDUCED
  )!;
  expect(group.steps.map((step) => step.kind)).toEqual(['spell']);
});

it('planGroup_keeps_the_teleport_sound_under_reduced_motion', () => {
  const group = planGroup(
    [
      {
        type: 'teleported',
        actor: 'aria',
        from_cell: [0, 1],
        to: [2, 2]
      } as unknown as GameEvent
    ],
    view(),
    REDUCED
  )!;
  expect(group.steps).toEqual([
    { kind: 'cue', cue: 'teleport', durationMs: 0 }
  ]);
});

it('planGroup_skips_the_pause_before_the_outcome_under_reduced_motion', () => {
  const group = planGroup([ended('wolves')], view(), REDUCED)!;
  expect(group.steps).toEqual([{ kind: 'cue', cue: 'lose', durationMs: 0 }]);
});

function turnStarted(actor: string): GameEvent {
  return { type: 'turn_started', actor, round: 2 } as unknown as GameEvent;
}

it('planGroup_pauses_before_an_enemy_turn', () => {
  const group = planGroup([turnStarted('wolf_1')], view(), NORMAL)!;
  expect(group.steps).toEqual([{ kind: 'beat', durationMs: 500 }]);
});

it('planGroup_pauses_before_the_turn_of_an_enemy_the_party_cannot_see', () => {
  const group = planGroup(
    [turnStarted('unknown')],
    makeView({ creatures: [makeCreature({ id: 'aria' })] }),
    NORMAL
  )!;
  expect(group.steps).toEqual([{ kind: 'beat', durationMs: 500 }]);
});

it('planGroup_does_not_pause_before_a_hero_turn', () => {
  expect(planGroup([turnStarted('aria')], view(), NORMAL)).toBeNull();
});

it('planGroup_puts_the_pause_before_the_enemy_actions_and_keeps_it_under_reduced_motion', () => {
  const events = [turnStarted('wolf_1'), attack('wolf_1', 'aria', true)];
  expect(kinds(events)).toEqual(['beat', 'lunge']);
  expect(kinds(events, REDUCED)).toEqual(['beat']);
});
