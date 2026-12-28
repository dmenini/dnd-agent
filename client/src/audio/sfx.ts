import { CUES, SFX_BASE, type Cue } from './manifest';

const MUTE_KEY = 'dnd.sfx.muted';
const SPEED_RANGE = 0.1;

interface SfxOptions {
  random?: () => number;
  storage?: Storage;
  createContext?: () => AudioContext | null;
  fetchBytes?: (url: string) => Promise<ArrayBuffer>;
}

function defaultCreateContext(): AudioContext | null {
  const Context =
    window.AudioContext ??
    (window as unknown as { webkitAudioContext?: typeof AudioContext })
      .webkitAudioContext;
  if (!Context) {
    return null;
  }
  try {
    return new Context();
  } catch {
    return null;
  }
}

async function defaultFetchBytes(url: string): Promise<ArrayBuffer> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Sound ${url} answered ${response.status}`);
  }
  return response.arrayBuffer();
}

function defaultStorage(): Storage | undefined {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

/** Plays the cue sounds through Web Audio. Starts on the first user gesture; every failure is silent. */
export class Sfx {
  private context: AudioContext | null = null;
  private buffers = new Map<Cue, AudioBuffer[]>();
  private playing = new Set<AudioBufferSourceNode>();
  private lastPicked = new Map<Cue, number>();
  private loading: Promise<void> | null = null;
  private mutedFlag: boolean;
  private readonly random: () => number;
  private readonly storage: Storage | undefined;
  private readonly createContext: () => AudioContext | null;
  private readonly fetchBytes: (url: string) => Promise<ArrayBuffer>;

  constructor(options: SfxOptions = {}) {
    this.random = options.random ?? Math.random;
    this.storage = options.storage ?? defaultStorage();
    this.createContext = options.createContext ?? defaultCreateContext;
    this.fetchBytes = options.fetchBytes ?? defaultFetchBytes;
    this.mutedFlag = this.storage?.getItem(MUTE_KEY) === 'true';
  }

  get muted(): boolean {
    return this.mutedFlag;
  }

  setMuted(value: boolean): void {
    this.mutedFlag = value;
    try {
      this.storage?.setItem(MUTE_KEY, String(value));
    } catch {
      // A full or blocked storage only loses the saved flag.
    }
    if (value) {
      this.stopAll();
    }
  }

  /** True once the browser lets the context make sound. */
  get running(): boolean {
    return this.context?.state === 'running';
  }

  /**
   * Creates the audio context, loads every file and asks the browser to start the context.
   * Safe to call again: a later gesture may be the one the browser accepts.
   */
  unlock(): Promise<void> {
    this.loading ??= this.load();
    const context = this.context;
    if (context && context.state !== 'running') {
      // Loading must not wait for this: a context that is not yet allowed to start never settles it.
      context.resume().catch(() => undefined);
    }
    return this.loading;
  }

  play(cue: Cue): void {
    const context = this.context;
    const variants = this.buffers.get(cue);
    if (this.mutedFlag || !context || !variants || variants.length === 0) {
      return;
    }
    try {
      const spec = CUES[cue];
      let pick = Math.min(
        Math.floor(this.random() * variants.length),
        variants.length - 1
      );
      // Never play the same variant twice in a row.
      if (variants.length > 1 && pick === this.lastPicked.get(cue)) {
        pick = (pick + 1) % variants.length;
      }
      this.lastPicked.set(cue, pick);
      const buffer = variants[pick]!;
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.playbackRate.value =
        1 - SPEED_RANGE / 2 + this.random() * SPEED_RANGE;
      const gain = context.createGain();
      gain.gain.value = spec.gain;
      source.connect(gain);
      gain.connect(context.destination);
      source.onended = () => this.playing.delete(source);
      this.playing.add(source);
      if (spec.maxSeconds === undefined) {
        source.start(0);
      } else {
        source.start(0, 0, spec.maxSeconds);
      }
    } catch {
      // A sound that cannot play must never break the board.
    }
  }

  stopAll(): void {
    for (const source of this.playing) {
      try {
        source.stop();
      } catch {
        // The source has already ended.
      }
    }
    this.playing.clear();
  }

  private async load(): Promise<void> {
    const context = this.createContext();
    if (!context) {
      return;
    }
    this.context = context;
    await Promise.all(
      (Object.keys(CUES) as Cue[]).map(async (cue) => {
        const decoded = await Promise.all(
          CUES[cue].files.map(async (file) => {
            try {
              const bytes = await this.fetchBytes(`${SFX_BASE}${file}`);
              return await context.decodeAudioData(bytes);
            } catch {
              return null;
            }
          })
        );
        this.buffers.set(
          cue,
          decoded.filter((buffer): buffer is AudioBuffer => buffer !== null)
        );
      })
    );
  }
}

export const sfx = new Sfx();
