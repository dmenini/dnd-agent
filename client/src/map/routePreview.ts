import type { Cell } from '../protocol/protocol';

export interface PreviewRequest {
  to: Cell;
  via: Cell[];
}

export function previewKey(request: PreviewRequest): string {
  return JSON.stringify([request.to, request.via]);
}

export interface PreviewQueue {
  /** The route the pointer now wants, or null for none. The newest call wins. */
  want(request: PreviewRequest | null): void;
  /** A reply or a failure arrived. Returns the request it answers. */
  settle(): PreviewRequest | null;
  /** The connection was lost: forget the request in flight and what was answered. What is wanted stays. */
  abort(): void;
  /** Forget what is wanted and what was answered. A request in flight stays, so its reply still pairs up. */
  reset(): void;
}

const DEFAULT_DELAY_MS = 100;

/**
 * Sends route previews one at a time. The server's reply carries no request id, so with one request in flight
 * every reply belongs to it. A wanted request waits until the pointer has rested for `delayMs`.
 */
export function createPreviewQueue(options: {
  /** Returns false when the request could not be sent; it is then not counted as in flight. */
  send: (request: PreviewRequest) => void | boolean;
  delayMs?: number;
}): PreviewQueue {
  const delayMs = options.delayMs ?? DEFAULT_DELAY_MS;
  let wanted: PreviewRequest | null = null;
  let inFlight: PreviewRequest | null = null;
  let lastSettledKey: string | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  function cancelTimer(): void {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
  }

  function sendWanted(): void {
    if (inFlight !== null || wanted === null) {
      return;
    }
    if (previewKey(wanted) === lastSettledKey) {
      return;
    }
    inFlight = wanted;
    if (options.send(wanted) === false) {
      inFlight = null;
    }
  }

  return {
    want(request) {
      wanted = request;
      cancelTimer();
      if (request === null) {
        return;
      }
      timer = setTimeout(() => {
        timer = null;
        sendWanted();
      }, delayMs);
    },
    settle() {
      const answered = inFlight;
      if (answered !== null) {
        lastSettledKey = previewKey(answered);
      }
      inFlight = null;
      if (timer === null) {
        sendWanted();
      }
      return answered;
    },
    abort() {
      cancelTimer();
      inFlight = null;
      lastSettledKey = null;
    },
    reset() {
      cancelTimer();
      wanted = null;
      lastSettledKey = null;
    }
  };
}
