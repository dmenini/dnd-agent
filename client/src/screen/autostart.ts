import type { SocketStatus } from '../services/GameSocket';

export type StartAction = 'new' | 'restart' | null;

export interface StartState {
  status: SocketStatus;
  gameId: string | null;
  hasView: boolean;
  errorCode: string | null;
  alreadyRequested: boolean;
}

/**
 * What the screen must do to get a game: start one when there is none, or start
 * over when the server no longer knows the stored game id (`no_game` after a rejoin).
 */
export function nextStartAction(state: StartState): StartAction {
  if (state.status !== 'open' || state.hasView || state.alreadyRequested) {
    return null;
  }
  if (state.gameId === null) {
    return 'new';
  }
  return state.errorCode === 'no_game' ? 'restart' : null;
}
