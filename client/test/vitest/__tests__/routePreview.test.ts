import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  createPreviewQueue,
  previewKey,
  type PreviewRequest
} from '../../../src/map/routePreview';

const DELAY_MS = 100;
const FIRST: PreviewRequest = { to: [1, 1], via: [] };
const SECOND: PreviewRequest = { to: [2, 1], via: [] };
const THIRD: PreviewRequest = { to: [3, 1], via: [[2, 0]] };

function setup() {
  const sent: PreviewRequest[] = [];
  const queue = createPreviewQueue({
    send: (request) => {
      sent.push(request);
    },
    delayMs: DELAY_MS
  });
  return { queue, sent };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

it('previewKey tells requests apart by destination and waypoints', () => {
  expect(previewKey(FIRST)).not.toBe(previewKey(SECOND));
  expect(previewKey(THIRD)).not.toBe(previewKey({ to: [3, 1], via: [] }));
  expect(previewKey(FIRST)).toBe(previewKey({ to: [1, 1], via: [] }));
});

it('want sends after the rest delay, not before', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS - 1);
  expect(sent).toEqual([]);
  vi.advanceTimersByTime(1);
  expect(sent).toEqual([FIRST]);
});

it('want replaces an earlier request during the delay', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS / 2);
  queue.want(SECOND);
  vi.advanceTimersByTime(DELAY_MS);
  expect(sent).toEqual([SECOND]);
});

it('only one request is in flight', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.want(SECOND);
  vi.advanceTimersByTime(DELAY_MS * 3);
  expect(sent).toEqual([FIRST]);
});

it('settle returns the request in flight and sends the newest kept one', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.want(SECOND);
  queue.want(THIRD);
  vi.advanceTimersByTime(DELAY_MS);
  expect(queue.settle()).toEqual(FIRST);
  expect(sent).toEqual([FIRST, THIRD]);
});

it('settle skips a kept request equal to the settled one', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.settle();
  expect(sent).toEqual([FIRST]);
});

it('want null cancels a send that has not happened', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  queue.want(null);
  vi.advanceTimersByTime(DELAY_MS * 2);
  expect(sent).toEqual([]);
});

it('want null does not cancel a request in flight', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.want(null);
  expect(queue.settle()).toEqual(FIRST);
  expect(sent).toEqual([FIRST]);
});

it('settle with nothing in flight returns null', () => {
  const { queue } = setup();
  expect(queue.settle()).toBeNull();
});

it('reset drops the wanted request and forgets the last answer', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.settle();
  queue.reset();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  expect(sent).toEqual([FIRST, FIRST]);
});

it('a send that reports false is not left in flight', () => {
  const sent: PreviewRequest[] = [];
  const queue = createPreviewQueue({
    send: (request) => {
      sent.push(request);
      return false;
    },
    delayMs: DELAY_MS
  });
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.want(SECOND);
  vi.advanceTimersByTime(DELAY_MS);
  expect(sent).toEqual([FIRST, SECOND]);
});

it('abort forgets the request in flight so the next one can be sent', () => {
  const { queue, sent } = setup();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  queue.abort();
  queue.want(FIRST);
  vi.advanceTimersByTime(DELAY_MS);
  expect(sent).toEqual([FIRST, FIRST]);
  expect(queue.settle()).toEqual(FIRST);
});
