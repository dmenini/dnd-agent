import type { PartyView, ServerMessage } from '../../protocol/protocol';
import { buildScene, type SceneToken } from '../scene';
import {
  DAMAGE_BLINK_COLOR,
  HEAL_COLOR,
  NEUTRAL_COLOR,
  damageColor
} from './palette';
import type { Cell, EffectGroup, EffectStep, Voice } from './types';

export type GameEvent = Extract<
  ServerMessage,
  { type: 'events' }
>['events'][number];

const UNKNOWN = 'unknown';
const SHOOT_DISTANCE = 2;
const SLIDE_MS_PER_CELL = 60;
const SLIDE_MIN_MS = 120;
const TELEPORT_MS = 240;
const LUNGE_MS = 220;
const SHOOT_MS = 200;
const DODGE_MS = 160;
const BLINK_MS = 300;
const SPELL_MS = 260;
const FADE_MS = 300;
const OUTCOME_BEAT_MS = 600;
const ENEMY_TURN_GAP_MS = 500;

function voiceOf(before: PartyView, id: string): Voice {
  const creature = before.creatures.find((candidate) => candidate.id === id);
  return creature?.kind === 'character' ||
    creature?.creature_type === 'humanoid'
    ? 'male'
    : 'monster';
}

function distance(from: Cell, to: Cell): number {
  return Math.max(Math.abs(from[0] - to[0]), Math.abs(from[1] - to[1]));
}

/** Token of a creature in the old view. `buildScene` skips dead foes, so a dead one is built as if it lived. */
function tokenOf(before: PartyView, id: string): SceneToken | undefined {
  const fromScene = buildScene(before).tokens.find((token) => token.id === id);
  if (fromScene) {
    return fromScene;
  }
  const creature = before.creatures.find((candidate) => candidate.id === id);
  if (!creature) {
    return undefined;
  }
  const revived = { ...creature, dead: false };
  const token = buildScene({ ...before, creatures: [revived] }).tokens.find(
    (candidate) => candidate.id === id
  );
  return token && { ...token, down: true };
}

/** Turns one live `events` message into animation steps, given the view from before it. */
export function planGroup(
  events: GameEvent[],
  before: PartyView,
  options: { reducedMotion: boolean }
): EffectGroup | null {
  const cells = new Map<string, Cell>();
  for (const creature of before.creatures) {
    if (creature.id !== UNKNOWN) {
      cells.set(creature.id, creature.position);
    }
  }
  const steps: EffectStep[] = [];
  const starts: EffectGroup['starts'] = {};

  function pinMover(id: string, cell: Cell): void {
    if (!options.reducedMotion && !(id in starts)) {
      const token = tokenOf(before, id);
      starts[id] = token ? { cell, token } : { cell };
    }
  }

  function slide(id: string, path: Cell[]): void {
    if (id === UNKNOWN || path.length === 0) {
      return;
    }
    const known = cells.get(id);
    const full = known ? [known, ...path] : path;
    cells.set(id, full[full.length - 1]!);
    if (full.length < 2 || options.reducedMotion) {
      return;
    }
    pinMover(id, full[0]!);
    steps.push({
      kind: 'slide',
      actor: id,
      path: full,
      durationMs: Math.max(SLIDE_MIN_MS, SLIDE_MS_PER_CELL * (full.length - 1))
    });
  }

  function spellTargets(from: number): { targets: Cell[]; color: number } {
    const targets: Cell[] = [];
    let color: number | null = null;
    let healed = false;
    for (const event of events.slice(from + 1)) {
      if (event.type === 'spell_cast') {
        break;
      }
      if (
        event.type !== 'damage_dealt' &&
        event.type !== 'healed' &&
        event.type !== 'condition_added'
      ) {
        continue;
      }
      if (event.type === 'damage_dealt') {
        color ??= damageColor(event.damage_type);
      } else if (event.type === 'healed') {
        healed = true;
      }
      const cell = cells.get(event.target);
      if (
        cell &&
        !targets.some((known) => known[0] === cell[0] && known[1] === cell[1])
      ) {
        targets.push(cell);
      }
    }
    return { targets, color: color ?? (healed ? HEAL_COLOR : NEUTRAL_COLOR) };
  }

  events.forEach((event, index) => {
    switch (event.type) {
      case 'moved':
      case 'pushed':
        slide(event.actor, event.path);
        break;
      case 'teleported': {
        if (event.actor === UNKNOWN) {
          break;
        }
        if (event.to) {
          cells.set(event.actor, event.to);
        }
        if (event.from_cell && event.to && options.reducedMotion) {
          steps.push({ kind: 'cue', cue: 'teleport', durationMs: 0 });
        } else if (event.from_cell && event.to) {
          pinMover(event.actor, event.from_cell);
          steps.push({
            kind: 'teleport',
            actor: event.actor,
            from: event.from_cell,
            to: event.to,
            durationMs: TELEPORT_MS
          });
        }
        break;
      }
      case 'attack_rolled': {
        const at = cells.get(event.actor);
        const toward = cells.get(event.target);
        if (!at || !toward) {
          break;
        }
        const ranged = distance(at, toward) > SHOOT_DISTANCE;
        // A spell attack follows its `spell_cast`: the spell has its own sound.
        const silent = events
          .slice(0, index)
          .some(
            (earlier) =>
              earlier.type === 'spell_cast' && earlier.actor === event.actor
          );
        if (options.reducedMotion) {
          if (ranged && !silent) {
            steps.push({ kind: 'cue', cue: 'bow', durationMs: 0 });
          }
          if (!event.hit) {
            steps.push({ kind: 'cue', cue: 'miss', durationMs: 0 });
          }
          break;
        }
        if (ranged) {
          steps.push({
            kind: 'shoot',
            actor: event.actor,
            at,
            toward,
            ...(silent ? { silent: true as const } : {}),
            durationMs: SHOOT_MS
          });
        } else {
          steps.push({
            kind: 'lunge',
            actor: event.actor,
            at,
            toward,
            crit: event.crit,
            durationMs: LUNGE_MS
          });
        }
        if (!event.hit) {
          steps.push({
            kind: 'dodge',
            target: event.target,
            at: toward,
            awayFrom: at,
            durationMs: DODGE_MS
          });
        }
        break;
      }
      case 'damage_dealt':
      case 'healed': {
        const at = cells.get(event.target);
        if (at) {
          steps.push({
            kind: 'blink',
            target: event.target,
            at,
            color: event.type === 'healed' ? HEAL_COLOR : DAMAGE_BLINK_COLOR,
            voice:
              event.type === 'healed' ? null : voiceOf(before, event.target),
            durationMs: BLINK_MS
          });
        }
        break;
      }
      case 'spell_cast': {
        const at = cells.get(event.actor);
        if (at) {
          steps.push({
            kind: 'spell',
            caster: event.actor,
            at,
            ...spellTargets(index),
            durationMs: SPELL_MS
          });
        }
        break;
      }
      case 'creature_downed': {
        const creature = before.creatures.find(
          (candidate) => candidate.id === event.target
        );
        const at = cells.get(event.target);
        if (!event.dead || !creature || !at) {
          break;
        }
        if (creature.party === before.party) {
          steps.push({
            kind: 'cue',
            cue:
              voiceOf(before, event.target) === 'male'
                ? 'death_male'
                : 'death_monster',
            durationMs: 0
          });
          break;
        }
        if (!(event.target in starts)) {
          const token = tokenOf(before, event.target);
          starts[event.target] = token ? { cell: at, token } : { cell: at };
        }
        steps.push({
          kind: 'fade',
          target: event.target,
          at,
          voice: voiceOf(before, event.target),
          durationMs: FADE_MS
        });
        break;
      }
      case 'turn_started': {
        // A short gap sets one enemy turn apart from the last. It is pacing, so reduced motion keeps it.
        const actor = before.creatures.find(
          (candidate) => candidate.id === event.actor
        );
        if (!actor || actor.party !== before.party) {
          steps.push({ kind: 'beat', durationMs: ENEMY_TURN_GAP_MS });
        }
        break;
      }
      case 'encounter_ended': {
        if (event.winner !== null) {
          if (!options.reducedMotion) {
            steps.push({ kind: 'beat', durationMs: OUTCOME_BEAT_MS });
          }
          steps.push({
            kind: 'cue',
            cue: event.winner === before.party ? 'win' : 'lose',
            durationMs: 0
          });
        }
        break;
      }
      default:
        break;
    }
  });

  return steps.length > 0 ? { steps, starts } : null;
}
