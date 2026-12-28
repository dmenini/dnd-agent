import { defineStore } from 'pinia';
import { ref } from 'vue';
import type {
  ClientMessage,
  Choice,
  Log,
  MovePreviewMessage,
  Narration,
  NpcPlan,
  PartyView,
  PendingChoice,
  Question,
  SaveFile,
  ServerMessage
} from '../protocol/protocol';
import {
  GameSocket,
  type GameSocketOptions,
  type SocketStatus
} from '../services/GameSocket';

export const GAME_ID_STORAGE_KEY = 'dnd.gameId';
export const DEFAULT_WS_URL = 'ws://127.0.0.1:8000/ws';

export type GameEvent = Extract<
  ServerMessage,
  { type: 'events' }
>['events'][number];
export interface LiveEvents {
  seq: number;
  events: GameEvent[];
  before: PartyView | null;
}
const LIVE_EVENTS_KEPT = 32;

export type LogEntry = Log['entries'][number];
export type Cell = [number, number];
export type Route = Cell[];
export interface GamePrompt {
  promptId: number;
  pending: PendingChoice;
}
export interface GameError {
  code: string;
  message: string;
}

export type GameSocketLike = Pick<
  GameSocket,
  'connect' | 'disconnect' | 'send'
>;
export type GameSocketFactory = (options: GameSocketOptions) => GameSocketLike;

export const createRealSocket: GameSocketFactory = (options) =>
  new GameSocket(options);

function readStoredGameId(): string | null {
  try {
    return sessionStorage.getItem(GAME_ID_STORAGE_KEY);
  } catch {
    return null;
  }
}

function clearStoredGameId(): void {
  try {
    sessionStorage.removeItem(GAME_ID_STORAGE_KEY);
  } catch {
    // Storage can be unavailable; there is nothing to clear then.
  }
}

function writeStoredGameId(gameId: string): void {
  try {
    sessionStorage.setItem(GAME_ID_STORAGE_KEY, gameId);
  } catch {
    // Storage can be unavailable; the game still works without persistence.
  }
}

export function createGameStore(
  createSocket: GameSocketFactory,
  url: string = import.meta.env.VITE_WS_URL ?? DEFAULT_WS_URL
) {
  return defineStore('game', () => {
    const status = ref<SocketStatus>('closed');
    const gameId = ref<string | null>(readStoredGameId());
    const view = ref<PartyView | null>(null);
    const log = ref<LogEntry[]>([]);
    const liveEvents = ref<LiveEvents[]>([]);
    const prompt = ref<GamePrompt | null>(null);
    const movePreview = ref<MovePreviewMessage | null>(null);
    const npcPlan = ref<NpcPlan | null>(null);
    const lastSave = ref<SaveFile | null>(null);
    const lastError = ref<GameError | null>(null);
    const chatBusy = ref(false);
    // The last line the server echoed: the chat input keeps its text until the server accepts it.
    const acceptedSay = ref<{ text: string; seq: number } | null>(null);

    // Route previews are fire-and-forget: a failed one is a normal answer, not an error to show.
    const previewFailures = ref(0);
    let previewInFlight = false;
    // Rises each time the connection drops, so a preview that lost its reply is forgotten.
    const previewEpoch = ref(0);
    let socket: GameSocketLike | null = null;

    function fail(code: string, message: string): void {
      lastError.value = { code, message };
    }

    function transmit(message: ClientMessage, quiet = false): boolean {
      if (!quiet) {
        lastError.value = null;
      }
      if (!socket || !socket.send(message)) {
        if (!quiet) {
          fail('not_connected', 'The connection to the server is closed');
        }
        return false;
      }
      return true;
    }

    function handleMessage(message: ServerMessage): void {
      switch (message.type) {
        case 'joined':
          gameId.value = message.game_id;
          prompt.value = null;
          writeStoredGameId(message.game_id);
          break;
        case 'log':
          log.value = [...message.entries];
          break;
        case 'snapshot':
          view.value = message.view;
          if (message.view.pending === null) {
            prompt.value = null;
          }
          break;
        case 'events': {
          const eventsMessage: Extract<ServerMessage, { type: 'events' }> =
            message;
          log.value.push({
            type: 'events',
            events: eventsMessage.events
          } as LogEntry);
          // The snapshot follows the events, so the view is still the old one.
          liveEvents.value.push({
            seq: (liveEvents.value.at(-1)?.seq ?? 0) + 1,
            events: eventsMessage.events,
            before: view.value
          });
          if (liveEvents.value.length > LIVE_EVENTS_KEPT) {
            liveEvents.value.splice(
              0,
              liveEvents.value.length - LIVE_EVENTS_KEPT
            );
          }
          break;
        }
        case 'narration': {
          const narration: Narration = message;
          log.value.push({
            type: 'narration',
            actor: narration.actor,
            text: narration.text
          });
          break;
        }
        case 'entry':
          log.value.push(message.entry);
          if (message.entry.type === 'say') {
            acceptedSay.value = {
              text: message.entry.text,
              seq: (acceptedSay.value?.seq ?? 0) + 1
            };
          }
          break;
        case 'chat_status':
          chatBusy.value = message.busy;
          break;
        case 'prompt':
          prompt.value = {
            promptId: message.prompt_id,
            pending: message.pending
          };
          break;
        case 'move_preview':
          previewInFlight = false;
          movePreview.value = message;
          break;
        case 'npc_plan':
          npcPlan.value = message;
          break;
        case 'saved':
          lastSave.value = message.save;
          break;
        case 'error':
          if (previewInFlight) {
            previewInFlight = false;
            previewFailures.value += 1;
            break;
          }
          fail(message.code, message.message);
          break;
      }
    }

    function handleOpen(): void {
      if (gameId.value !== null) {
        transmit({ type: 'join', game_id: gameId.value });
      }
    }

    function connect(): void {
      if (socket) {
        return;
      }
      socket = createSocket({
        url,
        onMessage: handleMessage,
        onError: (message) => fail('client_error', message),
        onOpen: handleOpen,
        onStatus: (next) => {
          status.value = next;
          previewInFlight = false;
          previewEpoch.value += 1;
        }
      });
      socket.connect();
    }

    function disconnect(): void {
      socket?.disconnect();
      socket = null;
    }

    function newGame(encounter?: string, seed?: number): void {
      transmit({
        type: 'new_game',
        encounter: encounter ?? null,
        seed: seed ?? null
      });
    }

    function forgetGame(): void {
      gameId.value = null;
      view.value = null;
      log.value = [];
      prompt.value = null;
      movePreview.value = null;
      previewInFlight = false;
      npcPlan.value = null;
      chatBusy.value = false;
      acceptedSay.value = null;
      clearStoredGameId();
    }

    function join(id: string): void {
      transmit({ type: 'join', game_id: id });
    }

    /** Answers the open prompt; false when nothing was sent. */
    function choose(choice: Choice): boolean {
      if (!prompt.value) {
        fail('no_prompt', 'There is no choice to answer right now');
        return false;
      }
      const sent = transmit({
        type: 'choose',
        prompt_id: prompt.value.promptId,
        choice
      });
      if (sent) {
        prompt.value = null;
      }
      return sent;
    }

    /** Sends a line; false when nothing was sent. The input keeps the text until `acceptedSay` echoes it. */
    function say(text: string): boolean {
      const trimmed = text.trim();
      if (trimmed === '' || chatBusy.value) {
        return false;
      }
      return transmit({ type: 'say', text: trimmed });
    }

    /** Answers a question; a question of an older prompt can no longer be answered. */
    function answer(question: Question, index: number, promptId: number): void {
      const picked = question.answers[index];
      if (!picked || prompt.value?.promptId !== promptId) {
        return;
      }
      choose(picked.choice);
    }

    function previewMove(to: Cell, via: Route = []): boolean {
      previewInFlight = transmit(
        {
          type: 'preview_move',
          to,
          via: via as Extract<ClientMessage, { type: 'preview_move' }>['via']
        },
        true
      );
      return previewInFlight;
    }

    function save(): void {
      transmit({ type: 'save' });
    }

    function load(saveFile: SaveFile): void {
      transmit({ type: 'load', save: saveFile });
    }

    function setView(debug: boolean): void {
      transmit({ type: 'set_view', debug });
    }

    return {
      status,
      gameId,
      view,
      log,
      liveEvents,
      prompt,
      movePreview,
      previewFailures,
      previewEpoch,
      npcPlan,
      lastSave,
      lastError,
      chatBusy,
      acceptedSay,
      connect,
      disconnect,
      newGame,
      forgetGame,
      join,
      choose,
      say,
      answer,
      previewMove,
      save,
      load,
      setView
    };
  });
}

export const useGameStore = createGameStore(createRealSocket);
