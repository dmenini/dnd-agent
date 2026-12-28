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
  private running = new Set<AudioBufferSourceNode>();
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

  /** Creates the audio context and loads every file. Safe to call again. */
  unlock(): Promise<void> {
    this.loading ??= this.load();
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
      const buffer =
        variants[
          Math.min(
            Math.floor(this.random() * variants.length),
            variants.length - 1
          )
        ]!;
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.playbackRate.value =
        1 - SPEED_RANGE / 2 + this.random() * SPEED_RANGE;
      const gain = context.createGain();
      gain.gain.value = spec.gain;
      source.connect(gain);
      gain.connect(context.destination);
      source.onended = () => this.running.delete(source);
      this.running.add(source);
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
    for (const source of this.running) {
      try {
        source.stop();
      } catch {
        // The source has already ended.
      }
    }
    this.running.clear();
  }

  private async load(): Promise<void> {
    const context = this.createContext();
    if (!context) {
      return;
    }
    this.context = context;
    try {
      if (context.state === 'suspended') {
        await context.resume();
      }
    } catch {
      // The browser may still refuse; sounds start once it allows it.
    }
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
