import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { ServerMessage } from '../../../src/protocol/protocol';
import {
  CLOSE_CODE_POLICY_VIOLATION,
  CLOSE_CODE_REPLACED,
  GameSocket,
  type SocketStatus
} from '../../../src/services/GameSocket';
import { FakeWebSocket } from '../FakeWebSocket';

const URL = 'ws://localhost:8000/ws';

function createGameSocket() {
  const messages: ServerMessage[] = [];
  const errors: string[] = [];
  const statuses: SocketStatus[] = [];
  const onOpen = vi.fn();
  const gameSocket = new GameSocket({
    url: URL,
    onMessage: (message) => messages.push(message),
    onError: (message) => errors.push(message),
    onOpen,
    onStatus: (status) => statuses.push(status),
    createSocket: (url) => new FakeWebSocket(url) as unknown as WebSocket
  });
  return { gameSocket, messages, errors, statuses, onOpen };
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeWebSocket.reset();
});

afterEach(() => {
  vi.useRealTimers();
});

it('parses and forwards a server message', () => {
  const { gameSocket, messages, errors } = createGameSocket();
  gameSocket.connect();
  FakeWebSocket.latest().open();

  FakeWebSocket.latest().receive(
    JSON.stringify({ type: 'joined', game_id: 'abc' })
  );

  expect(messages).toEqual([{ type: 'joined', game_id: 'abc' }]);
  expect(errors).toEqual([]);
});

it('reports a non-JSON frame through onError and keeps the socket open', () => {
  const { gameSocket, messages, errors, statuses } = createGameSocket();
  gameSocket.connect();
  FakeWebSocket.latest().open();

  FakeWebSocket.latest().receive('not json {');

  expect(errors).toHaveLength(1);
  expect(messages).toEqual([]);
  expect(statuses).toEqual(['connecting', 'open']);
  expect(FakeWebSocket.latest().readyState).toBe(FakeWebSocket.OPEN);
});

it.each([[{ type: 'bogus' }], [{ nothing: true }], [null], [42]])(
  'reports a frame with an unknown type through onError (%j)',
  (frame) => {
    const { gameSocket, messages, errors } = createGameSocket();
    gameSocket.connect();
    FakeWebSocket.latest().open();

    FakeWebSocket.latest().receive(JSON.stringify(frame));

    expect(errors).toHaveLength(1);
    expect(messages).toEqual([]);
  }
);

it('send returns false while closed and true while open', () => {
  const { gameSocket } = createGameSocket();
  const message = { type: 'say', text: 'hello' } as const;
  expect(gameSocket.send(message)).toBe(false);

  gameSocket.connect();
  expect(gameSocket.send(message)).toBe(false);

  FakeWebSocket.latest().open();
  expect(gameSocket.send(message)).toBe(true);
  expect(FakeWebSocket.latest().sent).toEqual([JSON.stringify(message)]);

  FakeWebSocket.latest().drop();
  expect(gameSocket.send(message)).toBe(false);
});

it('reconnects after a drop with doubling delays 500, 1000, 2000 up to 8000 and calls onOpen again', () => {
  const { gameSocket, onOpen } = createGameSocket();
  gameSocket.connect();
  FakeWebSocket.latest().open();
  expect(onOpen).toHaveBeenCalledTimes(1);

  // The first drop waits 500 ms. Later attempts fail before opening, so the delay keeps doubling.
  const expectedDelays = [500, 1000, 2000, 4000, 8000, 8000];
  FakeWebSocket.latest().drop();
  for (const [index, delay] of expectedDelays.entries()) {
    const countBefore = FakeWebSocket.instances.length;
    vi.advanceTimersByTime(delay - 1);
    expect(FakeWebSocket.instances).toHaveLength(countBefore);
    vi.advanceTimersByTime(1);
    expect(FakeWebSocket.instances).toHaveLength(countBefore + 1);
    if (index < expectedDelays.length - 1) {
      FakeWebSocket.latest().drop();
    }
  }

  FakeWebSocket.latest().open();
  expect(onOpen).toHaveBeenCalledTimes(2);

  // The delay resets after a successful open.
  FakeWebSocket.latest().drop();
  const countBefore = FakeWebSocket.instances.length;
  vi.advanceTimersByTime(500);
  expect(FakeWebSocket.instances).toHaveLength(countBefore + 1);
});

it('does not reconnect after disconnect()', () => {
  const { gameSocket, statuses } = createGameSocket();
  gameSocket.connect();
  FakeWebSocket.latest().open();

  gameSocket.disconnect();
  vi.advanceTimersByTime(60_000);

  expect(FakeWebSocket.instances).toHaveLength(1);
  expect(statuses.at(-1)).toBe('closed');
});

it('does not reconnect when disconnect() is called while a reconnect is pending', () => {
  const { gameSocket } = createGameSocket();
  gameSocket.connect();
  FakeWebSocket.latest().open();
  FakeWebSocket.latest().drop();

  gameSocket.disconnect();
  vi.advanceTimersByTime(60_000);

  expect(FakeWebSocket.instances).toHaveLength(1);
});

it.each([
  [CLOSE_CODE_REPLACED, '', 'this game was joined from another tab'],
  [CLOSE_CODE_REPLACED, 'custom reason', 'custom reason'],
  [CLOSE_CODE_POLICY_VIOLATION, '', 'the server refused this origin']
])(
  'does not reconnect after close code %i (reason %j) and reports it',
  (code, reason, expectedError) => {
    const { gameSocket, errors, statuses } = createGameSocket();
    gameSocket.connect();
    FakeWebSocket.latest().open();

    FakeWebSocket.latest().close(code, reason);
    vi.advanceTimersByTime(60_000);

    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(errors).toEqual([expectedError]);
    expect(statuses.at(-1)).toBe('closed');
  }
);
