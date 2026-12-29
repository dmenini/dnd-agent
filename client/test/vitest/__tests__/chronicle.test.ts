import { expect, it } from 'vitest';
import type { LogEntry } from '../../../src/stores/GameStore';
import { nameLookup } from '../../../src/screen/creatures';
import { makeCreature, makeView } from '../factories';
import {
  buildChronicle,
  describeEvent,
  type Event
} from '../../../src/screen/chronicle';

const NAMES: Record<string, string> = { aria: 'Aria', wolf_1: 'Wolf 1' };
const nameOf = (id: string) => NAMES[id] ?? id;

function event(fields: object): Event {
  return fields as unknown as Event;
}

it.each([
  [{ type: 'moved', actor: 'aria', path: [], feet: 20 }, 'Aria moves 20 ft'],
  [
    {
      type: 'attack_rolled',
      actor: 'wolf_1',
      target: 'aria',
      attack: 'bite',
      total: 15,
      target_ac: 14,
      hit: true,
      crit: false
    },
    'Wolf 1 attacks Aria: 15 vs AC 14, hit'
  ],
  [
    {
      type: 'attack_rolled',
      actor: 'aria',
      target: 'wolf_1',
      attack: 'sword',
      total: 8,
      target_ac: 13,
      hit: false,
      crit: false
    },
    'Aria attacks Wolf 1: 8 vs AC 13, miss'
  ],
  [
    {
      type: 'attack_rolled',
      actor: 'aria',
      target: 'wolf_1',
      attack: 'sword',
      total: 22,
      target_ac: 13,
      hit: true,
      crit: true
    },
    'Aria attacks Wolf 1: 22 vs AC 13, critical hit'
  ],
  [
    {
      type: 'damage_dealt',
      target: 'aria',
      source: 'wolf_1',
      amount: 7,
      damage_type: 'piercing'
    },
    'Aria takes 7 piercing damage'
  ],
  [
    { type: 'healed', target: 'aria', source: 'aria', amount: 9 },
    'Aria regains 9 HP'
  ],
  [{ type: 'creature_downed', target: 'aria', dead: false }, 'Aria goes down'],
  [{ type: 'creature_downed', target: 'wolf_1', dead: true }, 'Wolf 1 dies'],
  [
    { type: 'death_save_rolled', actor: 'aria', roll: 14 },
    'Aria rolls a death save: 14'
  ],
  [
    { type: 'saving_throw_rolled', actor: 'aria', dc: 11, success: true },
    'Aria saves against DC 11: success'
  ],
  [
    { type: 'saving_throw_rolled', actor: 'aria', dc: 11, success: false },
    'Aria saves against DC 11: fail'
  ],
  [
    { type: 'condition_added', target: 'aria', condition: 'prone' },
    'Aria is prone'
  ],
  [
    { type: 'condition_removed', target: 'aria', condition: 'prone' },
    'Aria is no longer prone'
  ],
  [{ type: 'action_taken', actor: 'aria', action: 'dodge' }, 'Aria uses dodge'],
  [
    { type: 'spell_cast', actor: 'aria', spell: 'fire_bolt', slot: null },
    'Aria casts fire bolt'
  ],
  [
    { type: 'spell_cast', actor: 'aria', spell: 'shatter', slot: 2 },
    'Aria casts shatter (level 2)'
  ],
  [
    {
      type: 'pushed',
      actor: 'wolf_1',
      by: 'aria',
      path: [
        [1, 1],
        [2, 1]
      ]
    },
    'Wolf 1 is pushed 10 ft by Aria'
  ],
  [
    { type: 'teleported', actor: 'aria', from_cell: [1, 1], to: [4, 4] },
    'Aria teleports to 4,4'
  ],
  [
    { type: 'teleported', actor: 'aria', from_cell: [1, 1], to: null },
    'Aria vanishes'
  ],
  [
    { type: 'teleported', actor: 'aria', from_cell: null, to: [4, 4] },
    'Aria appears'
  ],
  [
    { type: 'teleported', actor: 'aria', from_cell: null, to: null },
    'Aria teleports'
  ],
  [
    {
      type: 'summon_appeared',
      owner: 'aria',
      summon: 'unknown',
      name: 'unknown',
      spell: 'conjure_animals',
      cell: [3, 2]
    },
    'Aria summons unknown with conjure animals'
  ],
  [
    { type: 'encounter_ended', result: 'victory', winner: 'heroes', round: 3 },
    'The fight ends'
  ]
])('describeEvent_words_%j', (fields, expected) => {
  expect(describeEvent(event(fields), nameOf)).toBe(expected);
});

it('describeEvent_omits_numbers_the_viewer_may_not_know', () => {
  const unknown = event({
    type: 'attack_rolled',
    actor: 'wolf_1',
    target: 'aria',
    attack: 'bite',
    total: null,
    target_ac: null,
    hit: true,
    crit: false
  });
  expect(describeEvent(unknown, nameOf)).toBe('Wolf 1 attacks Aria: hit');
});

it.each([
  'initiative_rolled',
  'turn_started',
  'turn_ended',
  'resource_spent',
  'reaction_offered'
])('describeEvent_returns_null_for_%s', (type) => {
  expect(describeEvent(event({ type, actor: 'aria' }), nameOf)).toBeNull();
});

it('buildChronicle_adds_a_round_divider_once_per_round', () => {
  const log = [
    {
      type: 'events',
      events: [event({ type: 'turn_started', actor: 'aria', round: 1 })]
    },
    {
      type: 'events',
      events: [event({ type: 'turn_started', actor: 'wolf_1', round: 1 })]
    },
    {
      type: 'events',
      events: [event({ type: 'turn_started', actor: 'aria', round: 2 })]
    }
  ] as unknown as LogEntry[];
  expect(buildChronicle(log, nameOf)).toEqual([
    { kind: 'round', round: 1 },
    { kind: 'round', round: 2 }
  ]);
});

it('buildChronicle_keeps_narration_and_say_entries_in_order', () => {
  const log = [
    { type: 'narration', actor: 'wolf_1', text: 'The wolf lunges.' },
    {
      type: 'events',
      events: [event({ type: 'moved', actor: 'aria', path: [], feet: 5 })]
    },
    { type: 'say', text: 'Hold the line!', ignored: false },
    { type: 'say', text: 'Too early', ignored: true }
  ] as unknown as LogEntry[];
  expect(buildChronicle(log, nameOf)).toEqual([
    { kind: 'narration', actor: 'wolf_1', text: 'The wolf lunges.' },
    { kind: 'line', text: 'Aria moves 5 ft' },
    { kind: 'say', text: 'Hold the line!', ignored: false },
    { kind: 'say', text: 'Too early', ignored: true }
  ]);
});

it('buildChronicle_falls_back_to_ids_for_unknown_creatures', () => {
  const log = [
    {
      type: 'events',
      events: [event({ type: 'moved', actor: 'ghost_9', path: [], feet: 10 })]
    }
  ] as unknown as LogEntry[];
  expect(buildChronicle(log, nameOf)).toEqual([
    { kind: 'line', text: 'ghost_9 moves 10 ft' }
  ]);
});

it.each([
  [{ total: 17, target_ac: null }, 'Aria attacks Wolf 1: rolls 17, hit'],
  [{ total: null, target_ac: 14 }, 'Aria attacks Wolf 1: AC 14, hit']
])('describeEvent_words_a_roll_with_one_known_number_%j', (known, expected) => {
  const rolled = event({
    type: 'attack_rolled',
    actor: 'aria',
    target: 'wolf_1',
    attack: 'sword',
    hit: true,
    crit: false,
    ...known
  });
  expect(describeEvent(rolled, nameOf)).toBe(expected);
});

it('describeEvent_words_action_ids_for_reading', () => {
  expect(
    describeEvent(
      event({ type: 'action_taken', actor: 'aria', action: 'second_wind' }),
      nameOf
    )
  ).toBe('Aria uses second wind');
});

it('buildChronicle_maps_a_question_entry_to_a_question_item', () => {
  const question = {
    text: 'Which one?',
    answers: [{ label: 'Goblin', choice: { type: 'dodge' } }]
  };
  const log = [
    { type: 'question', question, prompt_id: 3 }
  ] as unknown as LogEntry[];
  expect(buildChronicle(log, nameOf)).toEqual([
    { kind: 'question', question, promptId: 3 }
  ]);
});

it('describeEvent_names_a_summon_that_left_the_view', () => {
  const view = makeView({ creatures: [makeCreature()] }); // the summon is gone
  const nameOf = nameLookup(view);
  const appeared = event({
    type: 'summon_appeared',
    owner: 'aria',
    summon: 'aria.spiritual_weapon.1',
    name: 'Spiritual Weapon',
    spell: 'spiritual_weapon',
    cell: [3, 2]
  });
  const ended = event({
    type: 'summon_ended',
    summon: 'aria.spiritual_weapon.1',
    name: 'Spiritual Weapon',
    reason: 'concentration'
  });
  expect(describeEvent(appeared, nameOf)).toBe(
    'Aria summons Spiritual Weapon with spiritual weapon'
  );
  expect(describeEvent(ended, nameOf)).toBe('Spiritual Weapon vanishes');
});
