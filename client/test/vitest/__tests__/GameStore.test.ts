import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, expect, it } from 'vitest';
import type {
  ClientMessage,
  PendingChoice,
  Question,
  ServerMessage
} from '../../../src/protocol/protocol';
import type { GameSocketOptions } from '../../../src/services/GameSocket';
import {
  createGameStore,
  GAME_ID_STORAGE_KEY,
  type GameSocketLike
} from '../../../src/stores/GameStore';
import { makeView } from '../factories';

const PENDING = {
  actor: 'hero',
  kind: 'turn',
  options: [{ type: 'end_turn', cost: 'free', label: 'End turn' }]
} as unknown as PendingChoice;

function setup() {
  setActivePinia(createPinia());
  const sent: ClientMessage[] = [];
  const state = { open: true, connectCalls: 0 };
  let options!: GameSocketOptions;
  const fakeSocket: GameSocketLike = {
    connect: () => {
      state.connectCalls += 1;
    },
    disconnect: () => undefined,
    send: (message) => {
      if (!state.open) {
        return false;
      }
      sent.push(message);
      return true;
    }
  };
  const store = createGameStore((given) => {
    options = given;
    return fakeSocket;
  }, 'ws://test/ws')();
  store.connect();
  return {
    store,
    sent,
    state,
    receive: (message: ServerMessage) => options.onMessage(message),
    open: () => options.onOpen(),
    setStatus: (next: Parameters<GameSocketOptions['onStatus']>[0]) =>
      options.onStatus(next)
  };
}

function prompt(promptId: number): ServerMessage {
  return { type: 'prompt', prompt_id: promptId, pending: PENDING };
}

beforeEach(() => {
  sessionStorage.clear();
});

it('joined stores and persists the game id', () => {
  const { store, receive } = setup();
  receive({ type: 'joined', game_id: 'abc' });
  expect(store.gameId).toBe('abc');
  expect(sessionStorage.getItem(GAME_ID_STORAGE_KEY)).toBe('abc');
});

it('reads the stored game id when the store is created', () => {
  sessionStorage.setItem(GAME_ID_STORAGE_KEY, 'old');
  expect(setup().store.gameId).toBe('old');
});

it('connect creates the socket only once', () => {
  const { store, state } = setup();
  store.connect();
  expect(state.connectCalls).toBe(1);
});

it('log replaces and events append', () => {
  const { store, receive } = setup();
  receive({
    type: 'log',
    entries: [{ type: 'say', text: 'a', ignored: false }]
  });
  receive({
    type: 'log',
    entries: [{ type: 'say', text: 'b', ignored: false }]
  });
  receive({ type: 'narration', actor: 'orc', text: 'growls' });
  receive({ type: 'events', events: [] });
  expect(store.log).toEqual([
    { type: 'say', text: 'b', ignored: false },
    { type: 'narration', actor: 'orc', text: 'growls' },
    { type: 'events', events: [] }
  ]);
});

it('a prompt sets promptId and pending, and a later prompt replaces it', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  expect(store.prompt).toEqual({ promptId: 1, pending: PENDING });
  receive(prompt(2));
  expect(store.prompt?.promptId).toBe(2);
});

it('an illegal_choice error survives the re-prompt that follows it', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  receive({ type: 'error', code: 'illegal_choice', message: 'no' });
  receive(prompt(2));
  expect(store.prompt?.promptId).toBe(2);
  expect(store.lastError?.code).toBe('illegal_choice');
});

it('a new user action clears lastError', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  receive({ type: 'error', code: 'illegal_choice', message: 'no' });
  store.choose({ type: 'end_turn', bonus: false });
  expect(store.lastError).toBeNull();
});

it('choose sends the choice with the current promptId', () => {
  const { store, sent, receive } = setup();
  receive(prompt(7));
  store.choose({ type: 'end_turn', bonus: false });
  expect(sent).toEqual([
    {
      type: 'choose',
      prompt_id: 7,
      choice: { type: 'end_turn', bonus: false }
    }
  ]);
});

it('choose without a prompt sets lastError and sends nothing', () => {
  const { store, sent } = setup();
  expect(store.choose({ type: 'end_turn', bonus: false })).toBe(false);
  expect(sent).toEqual([]);
  expect(store.lastError?.code).toBe('no_prompt');
});

it('choose while the socket is closed sets lastError', () => {
  const { store, sent, state, receive } = setup();
  receive(prompt(1));
  state.open = false;
  expect(store.choose({ type: 'end_turn', bonus: false })).toBe(false);
  expect(sent).toEqual([]);
  expect(store.lastError?.code).toBe('not_connected');
});

it('an illegal_choice error keeps the prompt and sets lastError', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  receive({ type: 'error', code: 'illegal_choice', message: 'Too far' });
  expect(store.prompt?.promptId).toBe(1);
  expect(store.lastError).toEqual({
    code: 'illegal_choice',
    message: 'Too far'
  });
});

it('opening the socket sends join when a game id is stored and nothing otherwise', () => {
  const fresh = setup();
  fresh.open();
  expect(fresh.sent).toEqual([]);

  sessionStorage.setItem(GAME_ID_STORAGE_KEY, 'abc');
  const stored = setup();
  stored.open();
  expect(stored.sent).toEqual([{ type: 'join', game_id: 'abc' }]);
});

const COMPLETE_MESSAGES: [
  string,
  (store: ReturnType<typeof setup>['store']) => void,
  ClientMessage
][] = [
  [
    'newGame with defaults',
    (store) => store.newGame(),
    { type: 'new_game', encounter: null, seed: null }
  ],
  [
    'newGame with values',
    (store) => store.newGame('goblins', 3),
    { type: 'new_game', encounter: 'goblins', seed: 3 }
  ],
  ['say', (store) => store.say('hi'), { type: 'say', text: 'hi' }],
  [
    'previewMove without via',
    (store) => store.previewMove([1, 2]),
    { type: 'preview_move', to: [1, 2], via: [] }
  ],
  [
    'previewMove with via',
    (store) => store.previewMove([1, 2], [[0, 1]]),
    { type: 'preview_move', to: [1, 2], via: [[0, 1]] }
  ],
  ['save', (store) => store.save(), { type: 'save' }],
  ['setView', (store) => store.setView(true), { type: 'set_view', debug: true }]
];

it.each(COMPLETE_MESSAGES)(
  'each action sends the complete message: %s',
  (_name, action, expected) => {
    const { store, sent } = setup();
    action(store);
    expect(sent).toEqual([expected]);
  }
);

it('forgetGame clears the id and the stored key', () => {
  sessionStorage.setItem(GAME_ID_STORAGE_KEY, 'old');
  const { store } = setup();
  store.forgetGame();
  expect(store.gameId).toBeNull();
  expect(sessionStorage.getItem(GAME_ID_STORAGE_KEY)).toBeNull();
});

const SNAPSHOT_WITHOUT_PENDING = {
  type: 'snapshot',
  view: { pending: null }
} as unknown as ServerMessage;
const SNAPSHOT_WITH_PENDING = {
  type: 'snapshot',
  view: { pending: PENDING }
} as unknown as ServerMessage;

it('choose clears the open prompt once it is sent', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  expect(store.choose({ type: 'end_turn', bonus: false })).toBe(true);
  expect(store.prompt).toBeNull();
});

it('a snapshot without a pending choice clears the prompt', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  receive(SNAPSHOT_WITHOUT_PENDING);
  expect(store.prompt).toBeNull();
});

it('a snapshot with a pending choice keeps the prompt', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  receive(SNAPSHOT_WITH_PENDING);
  expect(store.prompt?.promptId).toBe(1);
});

it('joined clears the prompt', () => {
  const { store, receive } = setup();
  receive(prompt(1));
  receive({ type: 'joined', game_id: 'abc' });
  expect(store.prompt).toBeNull();
});

it('forgetGame also drops the old view, log and prompt', () => {
  const { store, receive } = setup();
  receive(SNAPSHOT_WITH_PENDING);
  receive(prompt(1));
  receive({
    type: 'log',
    entries: [{ type: 'say', text: 'hi', ignored: false }]
  });
  store.forgetGame();
  expect(store.view).toBeNull();
  expect(store.log).toEqual([]);
  expect(store.prompt).toBeNull();
});

const ILLEGAL_PREVIEW_ERROR: ServerMessage = {
  type: 'error',
  code: 'illegal_choice',
  message: 'No path'
};

it('previewMove keeps the last error', () => {
  const { store, receive } = setup();
  receive({ type: 'error', code: 'illegal_choice', message: 'no' });
  store.previewMove([1, 2]);
  expect(store.lastError?.code).toBe('illegal_choice');
});

it('an error after a preview does not set lastError and counts a failure', () => {
  const { store, receive } = setup();
  store.previewMove([1, 2]);
  receive(ILLEGAL_PREVIEW_ERROR);
  expect(store.lastError).toBeNull();
  expect(store.previewFailures).toBe(1);
});

it('an error with no preview in flight still sets lastError', () => {
  const { store, receive } = setup();
  receive(ILLEGAL_PREVIEW_ERROR);
  expect(store.lastError?.code).toBe('illegal_choice');
  expect(store.previewFailures).toBe(0);
});

it('a move preview reply ends the in-flight state', () => {
  const { store, receive } = setup();
  store.previewMove([1, 2]);
  receive({ type: 'move_preview', path: [[1, 2]], feet: 5, provokes: [] });
  receive(ILLEGAL_PREVIEW_ERROR);
  expect(store.lastError?.code).toBe('illegal_choice');
  expect(store.previewFailures).toBe(0);
});

it('previewMove on a closed socket reports false and shows no error', () => {
  const { store, state } = setup();
  state.open = false;
  expect(store.previewMove([1, 2])).toBe(false);
  expect(store.lastError).toBeNull();
});

it('a connection change ends the in-flight preview and bumps the epoch', () => {
  const { store, receive, setStatus } = setup();
  store.previewMove([1, 2]);
  const before = store.previewEpoch;
  setStatus('closed');
  expect(store.previewEpoch).toBe(before + 1);
  receive(ILLEGAL_PREVIEW_ERROR);
  expect(store.lastError?.code).toBe('illegal_choice');
  expect(store.previewFailures).toBe(0);
});

const QUESTION = {
  text: 'Which one?',
  answers: [
    {
      label: 'Goblin',
      choice: { type: 'attack', attack: 'bow', target: 'g1' }
    },
    { label: 'Wolf', choice: { type: 'dodge', bonus: false } }
  ]
} as unknown as Question;

it('an entry message appends to the log', () => {
  const { store, receive } = setup();
  receive({
    type: 'entry',
    entry: { type: 'say', text: 'hi', ignored: false }
  });
  expect(store.log).toEqual([{ type: 'say', text: 'hi', ignored: false }]);
});

it('a say echo marks the line as accepted', () => {
  const { store, receive } = setup();
  expect(store.acceptedSay).toBeNull();
  receive({
    type: 'entry',
    entry: { type: 'say', text: 'hi', ignored: false }
  });
  receive({
    type: 'entry',
    entry: { type: 'narration', actor: 'w', text: 'Growl' }
  });
  expect(store.acceptedSay).toEqual({ text: 'hi', seq: 1 });
  receive({ type: 'entry', entry: { type: 'say', text: 'hi', ignored: true } });
  expect(store.acceptedSay).toEqual({ text: 'hi', seq: 2 });
});

it('say on a closed socket reports it and accepts nothing', () => {
  const { store, sent, state } = setup();
  state.open = false;
  expect(store.say('hello')).toBe(false);
  expect(sent).toEqual([]);
  expect(store.acceptedSay).toBeNull();
  expect(store.lastError?.code).toBe('not_connected');
});

it('chat_status toggles chatBusy', () => {
  const { store, receive } = setup();
  receive({ type: 'chat_status', busy: true });
  expect(store.chatBusy).toBe(true);
  receive({ type: 'chat_status', busy: false });
  expect(store.chatBusy).toBe(false);
});

it('say trims the text', () => {
  const { store, sent } = setup();
  store.say('  hello  ');
  expect(sent).toEqual([{ type: 'say', text: 'hello' }]);
});

it('say sends nothing for blank text', () => {
  const { store, sent } = setup();
  store.say('   ');
  expect(sent).toEqual([]);
});

it('say sends nothing while the chat is busy', () => {
  const { store, sent, receive } = setup();
  receive({ type: 'chat_status', busy: true });
  store.say('hello');
  expect(sent).toEqual([]);
});

it('answer with a stale prompt id sends nothing', () => {
  const { store, sent, receive } = setup();
  receive(prompt(5));
  store.answer(QUESTION, 1, 4);
  expect(sent).toEqual([]);
  expect(store.prompt?.promptId).toBe(5);
});

it('answer with the open prompt id sends the answer choice', () => {
  const { store, sent, receive } = setup();
  receive(prompt(5));
  store.answer(QUESTION, 0, 5);
  expect(sent).toEqual([
    {
      type: 'choose',
      prompt_id: 5,
      choice: { type: 'attack', attack: 'bow', target: 'g1' }
    }
  ]);
});

it('answer ignores an unknown answer index', () => {
  const { store, sent, receive } = setup();
  receive(prompt(5));
  store.answer(QUESTION, 7, 5);
  expect(sent).toEqual([]);
});

it('GameStore_pushes_live_events_with_the_previous_view_and_a_rising_seq', () => {
  const { store, receive } = setup();
  const first = makeView({ round: 1 });
  const second = makeView({ round: 2 });
  receive({ type: 'events', events: [] });
  receive({ type: 'snapshot', view: first } as ServerMessage);
  receive({ type: 'events', events: [] });
  receive({ type: 'snapshot', view: second } as ServerMessage);
  expect(store.liveEvents.map((entry) => entry.seq)).toEqual([1, 2]);
  expect(store.liveEvents[0]!.before).toBeNull();
  expect(store.liveEvents[1]!.before).toEqual(first);
});

it('GameStore_keeps_only_the_last_32_live_events', () => {
  const { store, receive } = setup();
  for (let index = 0; index < 40; index += 1) {
    receive({ type: 'events', events: [] });
  }
  expect(store.liveEvents).toHaveLength(32);
  expect(store.liveEvents[0]!.seq).toBe(9);
  expect(store.liveEvents[31]!.seq).toBe(40);
});

it('GameStore_does_not_push_live_events_for_a_log_message', () => {
  const { store, receive } = setup();
  receive({
    type: 'log',
    entries: [{ type: 'events', events: [] }]
  } as ServerMessage);
  expect(store.liveEvents).toEqual([]);
});
