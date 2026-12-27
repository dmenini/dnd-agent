import { expect, it } from 'vitest';
import { nextStartAction } from '../../../src/screen/autostart';

const BASE = {
  status: 'open',
  gameId: null,
  hasView: false,
  errorCode: null,
  alreadyRequested: false
} as const;

it('nextStartAction_starts_a_game_when_open_and_none_exists', () => {
  expect(nextStartAction(BASE)).toBe('new');
});

it('nextStartAction_restarts_after_a_stale_game_id', () => {
  expect(
    nextStartAction({ ...BASE, gameId: 'old', errorCode: 'no_game' })
  ).toBe('restart');
});

it('nextStartAction_restarts_when_the_server_forgets_a_running_game', () => {
  expect(
    nextStartAction({
      ...BASE,
      gameId: 'old',
      hasView: true,
      errorCode: 'no_game'
    })
  ).toBe('restart');
});

it('nextStartAction_waits_for_the_server_to_answer_a_rejoin', () => {
  expect(nextStartAction({ ...BASE, gameId: 'old' })).toBeNull();
});

it.each([
  ['the socket is not open', { status: 'connecting' }],
  ['a view exists', { hasView: true }],
  ['a request is already out', { alreadyRequested: true }]
] as const)('nextStartAction_does_nothing_when_%s', (_name, override) => {
  expect(nextStartAction({ ...BASE, ...override })).toBeNull();
});
