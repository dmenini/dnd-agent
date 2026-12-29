import type { ClientMessage, ServerMessage } from '../protocol/protocol';

export type SocketStatus = 'connecting' | 'open' | 'closed';

export const SERVER_MESSAGE_TYPES = [
  'joined',
  'log',
  'snapshot',
  'events',
  'prompt',
  'move_preview',
  'narration',
  'npc_plan',
  'entry',
  'chat_status',
  'saved',
  'creation_state',
  'creation_reply',
  'hero_added',
  'campaign_saved',
  'campaign_loaded',
  'error'
] as const satisfies readonly ServerMessage['type'][];

// Fails to compile when the server protocol gains a message type that is missing from the list above.
type MissingServerType = Exclude<
  ServerMessage['type'],
  (typeof SERVER_MESSAGE_TYPES)[number]
>;
const noMissingServerType: [MissingServerType] extends [never] ? true : never =
  true;
void noMissingServerType;

export const CLOSE_CODE_REPLACED = 4000;
export const CLOSE_CODE_POLICY_VIOLATION = 1008;

const FINAL_CLOSE_REASONS = new Map<number, string>([
  [CLOSE_CODE_REPLACED, 'this game was joined from another tab'],
  [CLOSE_CODE_POLICY_VIOLATION, 'the server refused this origin']
]);

export const INITIAL_RECONNECT_DELAY_MS = 500;
export const MAX_RECONNECT_DELAY_MS = 8000;

export interface GameSocketOptions {
  url: string;
  onMessage: (message: ServerMessage) => void;
  onError: (message: string) => void;
  onOpen: () => void;
  onStatus: (status: SocketStatus) => void;
  createSocket?: (url: string) => WebSocket;
}

export class GameSocket {
  private socket: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private reconnectDelay = INITIAL_RECONNECT_DELAY_MS;
  private stopped = false;
  private readonly createSocket: (url: string) => WebSocket;

  constructor(private readonly options: GameSocketOptions) {
    this.createSocket = options.createSocket ?? ((url) => new WebSocket(url));
  }

  connect(): void {
    this.stopped = false;
    this.clearReconnectTimer();
    this.options.onStatus('connecting');
    const socket = this.createSocket(this.options.url);
    this.socket = socket;
    socket.onopen = () => {
      this.reconnectDelay = INITIAL_RECONNECT_DELAY_MS;
      this.options.onStatus('open');
      this.options.onOpen();
    };
    socket.onmessage = (event) => this.handleFrame(event.data);
    socket.onclose = (event) => {
      if (this.socket !== socket) {
        return;
      }
      this.socket = null;
      this.options.onStatus('closed');
      const finalReason = FINAL_CLOSE_REASONS.get(event.code);
      if (finalReason !== undefined) {
        this.stopped = true;
        this.options.onError(event.reason || finalReason);
        return;
      }
      this.scheduleReconnect();
    };
  }

  disconnect(): void {
    this.stopped = true;
    this.clearReconnectTimer();
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.close();
      this.options.onStatus('closed');
    }
  }

  send(message: ClientMessage): boolean {
    if (!this.socket || this.socket.readyState !== this.socket.OPEN) {
      return false;
    }
    this.socket.send(JSON.stringify(message));
    return true;
  }

  private handleFrame(frame: unknown): void {
    let parsed: unknown;
    try {
      parsed = JSON.parse(String(frame));
    } catch {
      this.options.onError('Received a frame that is not valid JSON');
      return;
    }
    const type = (parsed as { type?: unknown } | null)?.type;
    if (
      typeof type !== 'string' ||
      !(SERVER_MESSAGE_TYPES as readonly string[]).includes(type)
    ) {
      this.options.onError(
        `Received a message with an unknown type: ${String(type)}`
      );
      return;
    }
    this.options.onMessage(parsed as ServerMessage);
  }

  private scheduleReconnect(): void {
    if (this.stopped) {
      return;
    }
    const delay = this.reconnectDelay;
    this.reconnectDelay = Math.min(
      this.reconnectDelay * 2,
      MAX_RECONNECT_DELAY_MS
    );
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }
}
