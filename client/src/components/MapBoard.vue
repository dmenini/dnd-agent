<script setup lang="ts">
import { Application } from 'pixi.js';
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from 'vue';
import {
  boardTransform,
  cellAtPoint,
  cellRect,
  popoverPlacement,
  type BoardTransform
} from '../map/hitTest';
import { emptyOverlay, type Overlay } from '../map/overlay';
import { applyFrame } from '../map/applyFrame';
import { cueFor } from '../audio/cueFor';
import { sfx } from '../audio/sfx';
import { planGroup } from '../map/effects/planner';
import { EffectPlayer } from '../map/effects/player';
import type { Frame } from '../map/effects/types';
import { renderBoard, type BoardHandles } from '../map/renderBoard';
import { renderOverlay } from '../map/renderOverlay';
import { buildScene, type Scene } from '../map/scene';
import { colorOf } from '../map/theme';
import type { Cell, Choice, PartyView } from '../protocol/protocol';
import type { Chip } from '../screen/chips';
import { STRINGS } from '../strings';
import type { LiveEvents } from '../stores/GameStore';
import FoePopover from './FoePopover.vue';

export interface BoardPopover {
  cell: Cell;
  foeName: string;
  chips: Chip[];
}

const props = withDefaults(
  defineProps<{
    view: PartyView | null;
    overlay?: Overlay;
    label?: string | null;
    popover?: BoardPopover | null;
    liveEvents?: LiveEvents[];
  }>(),
  {
    overlay: () => emptyOverlay,
    label: null,
    popover: null,
    liveEvents: () => []
  }
);
const emit = defineEmits<{
  hover: [cell: Cell | null];
  cellClick: [payload: { cell: Cell; shift: boolean }];
  cellContext: [cell: Cell];
  boardKey: [event: KeyboardEvent];
  boardFocus: [focused: boolean];
  pick: [choice: Choice];
  closePopover: [];
  effectsChange: [busy: boolean];
}>();

const root = ref<HTMLDivElement | null>(null);
const container = ref<HTMLDivElement | null>(null);
const boxSize = ref({ width: 0, height: 0 });
let app: Application | null = null;
let resizeObserver: ResizeObserver | null = null;
let currentScene: Scene | null = null;
const currentTransform = ref<BoardTransform | null>(null);
const player = new EffectPlayer({
  onStepStart: (step) => {
    const cue = cueFor(step);
    if (cue) {
      sfx.play(cue);
    }
  },
  onSkip: () => sfx.stopAll()
});
// The player's `busy` getter is not reactive, so the template reads this mirror.
const effectsBusy = ref(false);
watch(effectsBusy, (busy) => emit('effectsChange', busy));
let handles: BoardHandles | null = null;
let lastFrame: Frame | null = null;
let handledSeq = props.liveEvents.at(-1)?.seq ?? 0;
let tickerCallback: ((ticker: { deltaMS: number }) => void) | null = null;

function draw(): void {
  if (!app || !props.view) {
    return;
  }
  currentScene = buildScene(props.view);
  handles = renderBoard(app.stage, currentScene);
  renderOverlay(app.stage, props.overlay);
  // A snapshot that lands mid-effect keeps the poses.
  if (lastFrame) {
    applyFrame(handles, lastFrame);
  }
  fit();
}

function tick(deltaMs: number): void {
  if (!handles) {
    return;
  }
  try {
    const frame = player.tick(deltaMs);
    if (frame) {
      applyFrame(handles, frame);
      lastFrame = frame;
    }
  } catch (error) {
    console.error('Board effects failed and were skipped', error);
    skipEffects();
  }
  effectsBusy.value = player.busy;
}

function skipEffects(): void {
  player.skip();
  lastFrame = null;
  if (handles) {
    applyFrame(handles, null);
  }
  effectsBusy.value = false;
  // The Skip button vanishes with the effects: keep keyboard focus on the board.
  void nextTick(() => {
    if (document.activeElement === document.body) {
      root.value?.focus();
    }
  });
}

defineExpose({ skipEffects });

function playLiveEvents(): void {
  const newer = props.liveEvents.filter((entry) => entry.seq > handledSeq);
  if (newer.length === 0) {
    return;
  }
  handledSeq = newer[newer.length - 1]!.seq;
  const view = props.view;
  if (!app || !view) {
    return;
  }
  const reducedMotion =
    window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ?? false;
  for (const entry of newer) {
    if (!entry.before) {
      continue;
    }
    const group = planGroup(entry.events, entry.before, { reducedMotion });
    if (group) {
      player.enqueue(group);
    }
  }
  effectsBusy.value = player.busy;
}

function fit(): void {
  if (!app || !currentScene) {
    return;
  }
  app.resize();
  const { width, height } = app.screen;
  const transform = boardTransform(
    width,
    height,
    currentScene.width,
    currentScene.height
  );
  app.stage.scale.set(transform.scale);
  app.stage.position.set(transform.offsetX, transform.offsetY);
  currentTransform.value = transform;
  boxSize.value = { width, height };
}

const POPOVER_WIDTH = 280;
const POPOVER_ENTRY_HEIGHT = 36;
const POPOVER_TITLE_HEIGHT = 32;
const LABEL_GAP = 6;
const LABEL_ROOM = 34;

function cellUnderPointer(event: MouseEvent): Cell | null {
  const box = root.value?.getBoundingClientRect();
  if (!box || !props.view || !currentTransform.value) {
    return null;
  }
  const point = { x: event.clientX - box.left, y: event.clientY - box.top };
  return cellAtPoint(
    point,
    currentTransform.value,
    props.view.width,
    props.view.height
  );
}

/** True for keyboard focus. A mouse click also focuses the board, but then no focus square should show. */
function onFocus(): void {
  let keyboard = true;
  try {
    keyboard = root.value?.matches(':focus-visible') ?? true;
  } catch {
    // An engine without :focus-visible: treat every focus as keyboard focus.
  }
  emit('boardFocus', keyboard);
}

function onPointerMove(event: PointerEvent): void {
  emit('hover', cellUnderPointer(event));
}

function onClick(event: MouseEvent): void {
  const cell = cellUnderPointer(event);
  if (cell !== null) {
    emit('cellClick', { cell, shift: event.shiftKey });
  }
}

function onContextMenu(event: MouseEvent): void {
  event.preventDefault();
  const cell = cellUnderPointer(event);
  if (cell !== null) {
    emit('cellContext', cell);
  }
}

const labelStyle = computed(() => {
  const cell = props.overlay.hoverCell;
  if (cell === null || !currentTransform.value) {
    return null;
  }
  const rect = cellRect(cell, currentTransform.value);
  const above = rect.y >= LABEL_ROOM;
  return {
    left: `${rect.x + rect.width / 2}px`,
    top: `${above ? rect.y - LABEL_GAP : rect.y + rect.height + LABEL_GAP}px`,
    transform: above ? 'translate(-50%, -100%)' : 'translate(-50%, 0)'
  };
});

const popoverStyle = computed(() => {
  if (!props.popover || !currentTransform.value) {
    return null;
  }
  const anchor = cellRect(props.popover.cell, currentTransform.value);
  const height =
    POPOVER_TITLE_HEIGHT + POPOVER_ENTRY_HEIGHT * props.popover.chips.length;
  const placement = popoverPlacement(anchor, boxSize.value, {
    width: POPOVER_WIDTH,
    height
  });
  return { left: `${placement.left}px`, top: `${placement.top}px` };
});

onMounted(async () => {
  const host = container.value;
  if (!host) {
    return;
  }
  const pixiApp = new Application();
  await pixiApp.init({
    background: colorOf('table'),
    antialias: true,
    // TODO: the density is read once; re-read it when the window moves to another screen.
    resolution: window.devicePixelRatio,
    autoDensity: true,
    resizeTo: host
  });
  await document.fonts?.load('600 20px "Source Serif 4"');
  if (!container.value) {
    pixiApp.destroy(true);
    return;
  }
  app = pixiApp;
  host.appendChild(pixiApp.canvas);
  resizeObserver = new ResizeObserver(fit);
  resizeObserver.observe(host);
  tickerCallback = (ticker) => tick(ticker.deltaMS);
  pixiApp.ticker.add(tickerCallback);
  draw();
});

watch(
  () => props.popover,
  async (current, previous) => {
    // The popover held the focus; when it goes, the keyboard player lands back on the board.
    if (current === null && previous !== null) {
      await nextTick();
      if (document.activeElement === document.body) {
        root.value?.focus();
      }
    }
  }
);
watch(() => props.view, draw);
watch(() => props.liveEvents.at(-1)?.seq, playLiveEvents);
watch(
  () => props.overlay,
  (overlay) => {
    if (app && currentScene) {
      renderOverlay(app.stage, overlay);
    }
  }
);

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  if (app && tickerCallback) {
    app.ticker.remove(tickerCallback);
  }
  tickerCallback = null;
  app?.destroy(true);
  app = null;
});
</script>

<template>
  <div
    ref="root"
    class="map-board"
    data-test="map-board"
    tabindex="0"
    @pointermove="onPointerMove"
    @pointerleave="emit('hover', null)"
    @click="onClick"
    @contextmenu="onContextMenu"
    @keydown.self="emit('boardKey', $event)"
    @focus="onFocus"
    @blur="emit('boardFocus', false)"
  >
    <div ref="container" class="canvas-host"></div>
    <div
      v-if="label !== null && labelStyle"
      class="label"
      :style="labelStyle"
      data-test="board-label"
    >
      {{ label }}
    </div>
    <button
      v-if="effectsBusy"
      type="button"
      class="skip-effects"
      data-test="skip-effects"
      @click.stop="skipEffects"
      @pointermove.stop
    >
      {{ STRINGS.skipEffects }}
    </button>
    <div
      v-if="popover && popoverStyle"
      class="popover-slot"
      :style="popoverStyle"
      @click.stop
      @pointermove.stop
    >
      <FoePopover
        :foe-name="popover.foeName"
        :chips="popover.chips"
        @pick="emit('pick', $event)"
        @close="emit('closePopover')"
      />
    </div>
  </div>
</template>

<style scoped>
.map-board {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 560px;
  flex: 1;
  outline: none;
}

.canvas-host {
  position: absolute;
  inset: 0;
}

.label {
  position: absolute;
  z-index: 2;
  padding: 3px 9px;
  border: 1px solid var(--line-strong);
  border-radius: 9px;
  background: var(--color-ground);
  color: var(--color-text);
  font-family: var(--font-display);
  font-size: 12px;
  white-space: nowrap;
  pointer-events: none;
}

.skip-effects {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 3;
  padding: 3px 10px;
  border: 1px solid var(--line-strong);
  border-radius: 9px;
  background: var(--color-ground);
  color: var(--color-text);
  font-family: var(--font-display);
  font-size: 12px;
  cursor: pointer;
}

.popover-slot {
  position: absolute;
  z-index: 3;
}

.map-board :deep(canvas) {
  display: block;
}
</style>
