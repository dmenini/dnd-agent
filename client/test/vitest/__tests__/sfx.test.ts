import { beforeEach, expect, it, vi } from 'vitest';
import { CUES } from '../../../src/audio/manifest';
import { Sfx } from '../../../src/audio/sfx';

class FakeSource {
  buffer: { name: string } | null = null;
  playbackRate = { value: 1 };
  startArgs: unknown[] | null = null;
  stopped = false;
  onended: (() => void) | null = null;
  gainValue = 1;
  connect() {}
  start(...args: unknown[]) {
    this.startArgs = args;
  }
  stop() {
    this.stopped = true;
  }
}

class FakeContext {
  state = 'suspended';
  destination = {};
  sources: FakeSource[] = [];
  gains: { gain: { value: number } }[] = [];
  resume = vi.fn(async () => {
    this.state = 'running';
  });
  createBufferSource() {
    const source = new FakeSource();
    this.sources.push(source);
    return source;
  }
  createGain() {
    const node = { gain: { value: 1 }, connect() {} };
    this.gains.push(node);
    return node;
  }
  async decodeAudioData(bytes: ArrayBuffer) {
    return { name: new TextDecoder().decode(bytes) };
  }
}

function memoryStorage(initial: Record<string, string> = {}): Storage {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
    clear: () => data.clear(),
    key: () => null,
    get length() {
      return data.size;
    }
  } as Storage;
}

const fetchBytes = async (url: string) => new TextEncoder().encode(url).buffer;

let context: FakeContext;

function makeSfx(overrides: ConstructorParameters<typeof Sfx>[0] = {}): Sfx {
  return new Sfx({
    random: () => 0,
    storage: memoryStorage(),
    createContext: () => context as unknown as AudioContext,
    fetchBytes,
    ...overrides
  });
}

beforeEach(() => {
  context = new FakeContext();
});

it('play_before_unlock_does_nothing', () => {
  const sfx = makeSfx();
  sfx.play('spell');
  expect(context.sources).toHaveLength(0);
});

it('play_after_unlock_starts_one_source_with_the_cue_gain', async () => {
  const sfx = makeSfx();
  await sfx.unlock();
  sfx.play('win');
  expect(context.sources).toHaveLength(1);
  expect(context.gains.at(-1)!.gain.value).toBe(CUES.win.gain);
  expect(context.sources[0]!.buffer).toEqual({ name: '/sfx/win.wav' });
  expect(context.resume).toHaveBeenCalled();
});

it('play_picks_the_variant_from_the_random_value', async () => {
  const picks = [0, 0.99];
  const first = makeSfx({ random: () => picks[0]! });
  await first.unlock();
  first.play('miss');
  const second = makeSfx({ random: () => picks[1]! });
  await second.unlock();
  second.play('miss');
  expect(context.sources[0]!.buffer).toEqual({ name: '/sfx/miss-1.wav' });
  expect(context.sources[1]!.buffer).toEqual({ name: '/sfx/miss-5.wav' });
});

it('play_limits_the_length_when_the_cue_has_max_seconds', async () => {
  const sfx = makeSfx();
  await sfx.unlock();
  sfx.play('heal');
  expect(context.sources[0]!.startArgs).toEqual([0, 0, CUES.heal.maxSeconds]);
});

it('play_changes_the_speed_within_five_percent', async () => {
  const sfx = makeSfx({ random: () => 0.999 });
  await sfx.unlock();
  sfx.play('spell');
  expect(context.sources[0]!.playbackRate.value).toBeCloseTo(1.05, 2);
});

it('muted_play_does_nothing_and_the_flag_is_saved', async () => {
  const storage = memoryStorage();
  const sfx = makeSfx({ storage });
  await sfx.unlock();
  sfx.setMuted(true);
  sfx.play('spell');
  expect(context.sources).toHaveLength(0);
  expect(storage.getItem('dnd.sfx.muted')).toBe('true');
  expect(makeSfx({ storage }).muted).toBe(true);
});

it('set_muted_true_stops_running_sources', async () => {
  const sfx = makeSfx();
  await sfx.unlock();
  sfx.play('spell');
  sfx.setMuted(true);
  expect(context.sources[0]!.stopped).toBe(true);
});

it('stop_all_stops_every_running_source', async () => {
  const sfx = makeSfx();
  await sfx.unlock();
  sfx.play('spell');
  sfx.play('win');
  sfx.stopAll();
  expect(context.sources.every((source) => source.stopped)).toBe(true);
});

it('an_ended_source_is_not_stopped_again', async () => {
  const sfx = makeSfx();
  await sfx.unlock();
  sfx.play('spell');
  context.sources[0]!.onended?.();
  sfx.stopAll();
  expect(context.sources[0]!.stopped).toBe(false);
});

it('without_an_audio_context_play_is_a_no_op', async () => {
  const sfx = makeSfx({ createContext: () => null });
  await sfx.unlock();
  expect(() => sfx.play('spell')).not.toThrow();
});

it('a_failed_fetch_for_one_file_does_not_break_the_others', async () => {
  const sfx = makeSfx({
    fetchBytes: async (url: string) => {
      if (url.endsWith('spell.wav')) {
        throw new Error('network');
      }
      return fetchBytes(url);
    }
  });
  await sfx.unlock();
  sfx.play('spell');
  sfx.play('win');
  expect(context.sources).toHaveLength(1);
  expect(context.sources[0]!.buffer).toEqual({ name: '/sfx/win.wav' });
});

it('unlock_twice_loads_the_files_once', async () => {
  const loader = vi.fn(fetchBytes);
  const sfx = makeSfx({ fetchBytes: loader });
  await sfx.unlock();
  const count = loader.mock.calls.length;
  await sfx.unlock();
  expect(loader.mock.calls).toHaveLength(count);
});

it('unlock_loads_the_files_even_when_resume_never_settles', async () => {
  context.resume = vi.fn(() => new Promise<void>(() => undefined));
  const sfx = makeSfx();
  await sfx.unlock();
  sfx.play('spell');
  expect(context.sources).toHaveLength(1);
  expect(sfx.running).toBe(false);
});

it('unlock_tries_to_resume_again_on_every_call_until_running', async () => {
  context.resume = vi.fn(async () => undefined);
  const sfx = makeSfx();
  await sfx.unlock();
  await sfx.unlock();
  expect(context.resume).toHaveBeenCalledTimes(2);
  context.state = 'running';
  await sfx.unlock();
  expect(context.resume).toHaveBeenCalledTimes(2);
  expect(sfx.running).toBe(true);
});

it('play_does_not_repeat_the_variant_it_played_last', async () => {
  const sfx = makeSfx({ random: () => 0 });
  await sfx.unlock();
  sfx.play('miss');
  sfx.play('miss');
  sfx.play('miss');
  expect(context.sources.map((source) => source.buffer)).toEqual([
    { name: '/sfx/miss-1.wav' },
    { name: '/sfx/miss-2.wav' },
    { name: '/sfx/miss-1.wav' }
  ]);
});
