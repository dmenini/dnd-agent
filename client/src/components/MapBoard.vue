<script setup lang="ts">
import { Application } from 'pixi.js';
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { boardTransform, type BoardTransform } from '../map/hitTest';
import { emptyOverlay, type Overlay } from '../map/overlay';
import { renderBoard } from '../map/renderBoard';
import { renderOverlay } from '../map/renderOverlay';
import { buildScene, type Scene } from '../map/scene';
import { colorOf } from '../map/theme';
import type { PartyView } from '../protocol/protocol';

const props = withDefaults(
  defineProps<{ view: PartyView | null; overlay?: Overlay }>(),
  { overlay: () => emptyOverlay }
);

const container = ref<HTMLDivElement | null>(null);
let app: Application | null = null;
let resizeObserver: ResizeObserver | null = null;
let currentScene: Scene | null = null;
const currentTransform = ref<BoardTransform | null>(null);

function draw(): void {
  if (!app || !props.view) {
    return;
  }
  currentScene = buildScene(props.view);
  renderBoard(app.stage, currentScene);
  renderOverlay(app.stage, props.overlay);
  fit();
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
}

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
  draw();
});

watch(() => props.view, draw);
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
  app?.destroy(true);
  app = null;
});
</script>

<template>
  <div ref="container" class="map-board" data-test="map-board"></div>
</template>

<style scoped>
.map-board {
  width: 100%;
  height: 100%;
  min-height: 560px;
  flex: 1;
}

.map-board :deep(canvas) {
  display: block;
}
</style>
