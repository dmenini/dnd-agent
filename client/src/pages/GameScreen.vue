<script setup lang="ts">
import { STRINGS } from '../strings';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import ActionChips from '../components/ActionChips.vue';
import ChipTooltip from '../components/ChipTooltip.vue';
import { buildTooltip } from '../screen/tooltip';
import CastTray from '../components/CastTray.vue';
import ChatInput from '../components/ChatInput.vue';
import ChronicleThread from '../components/ChronicleThread.vue';
import InitiativeStrip from '../components/InitiativeStrip.vue';
import MapBoard from '../components/MapBoard.vue';
import SheetStrip from '../components/SheetStrip.vue';
import StatusBar from '../components/StatusBar.vue';
import TurnBanner from '../components/TurnBanner.vue';
import type { Choice } from '../protocol/protocol';
import { nextStartAction } from '../screen/autostart';
import { startParamsFrom } from '../screen/startParams';
import { useLayoutMode } from '../screen/useLayoutMode';
import { isDistinct } from '../screen/intent';
import { buildBanner } from '../screen/banner';
import {
  buildChips,
  endTurnChoice,
  offersSummonCommands,
  foeChoiceChips,
  type Chip
} from '../screen/chips';
import { buildChronicle } from '../screen/chronicle';
import { nameLookup } from '../screen/creatures';
import { buildInitiative } from '../screen/initiative';
import { keyAction } from '../screen/keys';
import { buildSheet, pickSheetHero } from '../screen/sheet';
import { useCastFlow } from '../screen/useCastFlow';
import { useBoardInteraction } from '../screen/useBoardInteraction';
import { useGameStore } from '../stores/GameStore';

const store = useGameStore();
const layout = useLayoutMode();
// A URL naming an encounter starts it at once, over any stored game. The address is then cleaned,
// so a reload rejoins the game instead of starting it again.
const urlParams = startParamsFrom(window.location.search);
if (urlParams.encounter !== undefined || urlParams.seed !== undefined) {
  store.forgetGame();
  window.history.replaceState(
    window.history.state,
    '',
    window.location.pathname
  );
}
const startRequested = ref(false);
const sheetHeroId = ref<string | null>(null);
const chatInput = ref<InstanceType<typeof ChatInput> | null>(null);

const view = computed(() => store.view);
const boardRef = ref<InstanceType<typeof MapBoard> | null>(null);

const nameOf = computed(() =>
  view.value ? nameLookup(view.value) : (id: string) => id
);
// The open prompt counts only while the view still has a pending choice for the same actor.
const openPending = computed(() => {
  const prompted = store.prompt?.pending ?? null;
  const viewed = view.value?.pending ?? null;
  return prompted !== null && viewed !== null && prompted.actor === viewed.actor
    ? prompted
    : null;
});
const chips = computed(() =>
  buildChips(openPending.value, nameOf.value, view.value?.outcome != null)
);
const foeChips = computed(() =>
  view.value?.outcome != null
    ? new Map<string, Chip[]>()
    : foeChoiceChips(openPending.value)
);
const endTurn = computed(() =>
  view.value?.outcome ? null : endTurnChoice(openPending.value)
);
const summonCommands = computed(
  () => !view.value?.outcome && offersSummonCommands(openPending.value)
);
const cast = useCastFlow({
  view,
  pending: openPending,
  promptId: computed(() => store.prompt?.promptId ?? null),
  nameOf,
  choose: sendChoice,
  lastError: computed(() => store.lastError)
});
const hintItems = computed<readonly string[]>(() => {
  if (cast.mode.value === 'aim') {
    return board.overlay.value.aim?.protect.length
      ? [...STRINGS.tray.hints.aim, STRINGS.tray.hints.protect]
      : STRINGS.tray.hints.aim;
  }
  if (cast.mode.value === 'intent') {
    const count = cast.targetCount.value;
    if (count === null) {
      return STRINGS.tray.hints.back;
    }
    if (cast.state.value !== null && isDistinct(cast.state.value)) {
      return STRINGS.tray.hints.targetsDistinct;
    }
    return count > 1 ? STRINGS.tray.hints.targets : STRINGS.tray.hints.target;
  }
  return board.hasMove.value ? STRINGS.board.hints : [STRINGS.hint];
});
const board = useBoardInteraction({
  view,
  pending: openPending,
  promptId: computed(() => store.prompt?.promptId ?? null),
  foeChips,
  nameOf,
  store,
  choose: sendChoice,
  cast
});
// The board still plays the last effects: the outcome banner waits for them.
const boardBusy = ref(false);
const banner = computed(() =>
  view.value
    ? buildBanner(
        boardBusy.value && view.value.outcome
          ? { ...view.value, outcome: null }
          : view.value,
        cast.casting.value
      )
    : null
);
const initiative = computed(() =>
  view.value ? buildInitiative(view.value) : []
);
const chronicle = computed(() => buildChronicle(store.log, nameOf.value));
const sheet = computed(() => {
  if (!view.value || sheetHeroId.value === null) {
    return null;
  }
  return buildSheet(view.value, sheetHeroId.value);
});

watch(
  view,
  (current) => {
    if (current) {
      sheetHeroId.value = pickSheetHero(current, sheetHeroId.value);
    }
  },
  { immediate: true }
);

watch(
  () => [store.status, store.gameId, store.view, store.lastError] as const,
  ([status, gameId, currentView, error]) => {
    if (status !== 'open') {
      startRequested.value = false;
    }
    const action = nextStartAction({
      status,
      gameId,
      hasView: currentView !== null,
      errorCode: error?.code ?? null,
      alreadyRequested: startRequested.value
    });
    if (action === null) {
      return;
    }
    startRequested.value = true;
    if (action === 'restart') {
      store.forgetGame();
    }
    startGame();
  },
  { immediate: true }
);

/** Sending an answer ends the rest of the effect queue at once. */
function sendChoice(choice: Choice): boolean {
  boardRef.value?.skipEffects();
  return store.choose(choice);
}

function choose(choice: Choice): void {
  sendChoice(choice);
}

function sendText(text: string): void {
  if (store.prompt) {
    boardRef.value?.skipEffects();
  }
  store.say(text);
}

/** Starts the encounter named in the URL, or the server default. */
function startGame(): void {
  store.newGame(urlParams.encounter, urlParams.seed);
}

function startNewFight(): void {
  store.forgetGame();
  startGame();
}

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return (
    ['INPUT', 'TEXTAREA'].includes(target.tagName) || target.isContentEditable
  );
}

function boardElement(): HTMLElement | null {
  return document.querySelector<HTMLElement>('[data-test="map-board"]');
}

function focusBoard(): void {
  boardElement()?.focus();
}

const hoveredChip = ref<{ chip: Chip; anchor: DOMRect } | null>(null);
const tooltip = computed(() => {
  const hovered = hoveredChip.value;
  const actor = view.value?.creatures.find(
    (creature) => creature.id === openPending.value?.actor
  );
  return hovered === null || cast.mode.value !== 'idle'
    ? null
    : buildTooltip(hovered.chip, actor);
});

watch(
  () => [openPending.value, cast.mode.value],
  () => {
    hoveredChip.value = null;
  }
);

function onChipHover(chip: Chip | null, anchor: DOMRect | null): void {
  hoveredChip.value =
    chip !== null && anchor !== null ? { chip, anchor } : null;
}

function pickChip(chip: Chip): void {
  hoveredChip.value = null;
  cast.begin(chip);
}

function onKeydown(event: KeyboardEvent): void {
  // "/" jumps from the board to the chat input, unless the foe popover holds the keys.
  if (
    event.key === '/' &&
    !event.ctrlKey &&
    !event.metaKey &&
    !event.altKey &&
    event.target === boardElement() &&
    board.popover.value === null
  ) {
    event.preventDefault();
    chatInput.value?.focus();
    return;
  }
  if (event.key === 'Escape' && !isTyping(event.target)) {
    board.onEscape();
    return;
  }
  if (
    event.key === 'Enter' &&
    cast.mode.value !== 'idle' &&
    !isTyping(event.target) &&
    event.target !== boardElement() &&
    !(event.target instanceof HTMLButtonElement)
  ) {
    event.preventDefault();
    cast.confirm();
    return;
  }
  const action = keyAction(
    {
      key: event.key,
      ctrlKey: event.ctrlKey,
      metaKey: event.metaKey,
      altKey: event.altKey,
      typing: isTyping(event.target),
      intentOpen: cast.mode.value !== 'idle'
    },
    chips.value,
    endTurn.value
  );
  if (action) {
    event.preventDefault();
    if (action.type === 'choose') {
      choose(action.choice);
    } else {
      hoveredChip.value = null;
      cast.beginIntent(action.intent);
    }
  }
}

// A press anywhere but on the board closes the foe popover.
function onPointerdown(event: Event): void {
  const target = event.target;
  const onBoard =
    target instanceof Element && target.closest('[data-test="map-board"]');
  if (!onBoard && board.popover.value !== null) {
    board.onClosePopover();
  }
}

onMounted(() => {
  store.connect();
  window.addEventListener('keydown', onKeydown);
  window.addEventListener('pointerdown', onPointerdown);
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown);
  window.removeEventListener('pointerdown', onPointerdown);
});
</script>

<template>
  <div
    class="screen"
    :class="{ compact: layout !== 'wide', stacked: layout === 'stacked' }"
  >
    <header class="top">
      <div class="brand">{{ STRINGS.tableTitle }}</div>
      <InitiativeStrip :entries="initiative" :round="view?.round ?? 1" />
      <StatusBar :status="store.status" :error="store.lastError" />
    </header>
    <div class="body">
      <main class="table">
        <TurnBanner
          v-if="banner"
          :model="banner"
          @end-turn="endTurn && choose(endTurn)"
          @new-fight="startNewFight"
        />
        <div v-else class="banner-placeholder"></div>
        <div class="boardwrap">
          <MapBoard
            ref="boardRef"
            :view="view"
            :live-events="store.liveEvents"
            :overlay="board.overlay.value"
            :label="board.label.value"
            :popover="board.popover.value"
            @hover="board.onHover"
            @cell-click="board.onCellClick"
            @cell-context="board.onCellContext"
            @board-key="board.onBoardKey"
            @board-focus="board.onBoardFocus"
            @pick="board.onPick"
            @close-popover="board.onClosePopover"
            @effects-change="boardBusy = $event"
          />
        </div>
        <p class="hint">
          <span v-for="item in hintItems" :key="item" data-test="hint-item">{{
            item
          }}</span>
        </p>
      </main>
      <aside class="side">
        <SheetStrip :sheet="sheet" />
        <ChronicleThread
          :items="chronicle"
          :open-prompt-id="store.prompt?.promptId ?? null"
          @answer="
            (item, index) => store.answer(item.question, index, item.promptId)
          "
        />
        <div class="compose">
          <p v-if="summonCommands" class="notice" data-test="summon-notice">
            {{ STRINGS.summonUnsupported }}
          </p>
          <CastTray
            v-if="cast.tray.value"
            :model="cast.tray.value"
            @pick-slot="cast.pickSlot"
            @pick-condition="cast.pickCondition"
            @remove-pick="cast.contextFoe"
            @confirm="cast.confirm"
            @back="cast.back"
          />
          <ActionChips
            v-else
            :chips="chips"
            @pick="pickChip"
            @hover="onChipHover"
          />
          <ChatInput
            ref="chatInput"
            :busy="store.chatBusy"
            :accepted="store.acceptedSay"
            @send="sendText"
            @leave="focusBoard"
          />
        </div>
      </aside>
    </div>
    <ChipTooltip :model="tooltip" :anchor="hoveredChip?.anchor ?? null" />
  </div>
</template>

<style scoped>
.screen {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--color-ground);
}
.top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: var(--size-header);
  flex: none;
  padding: 0 24px;
  background: var(--color-bar);
  border-bottom: 1px solid var(--line);
}
.brand {
  width: 300px;
  font-family: var(--font-display);
  font-size: 16px;
  color: var(--color-muted);
}
.top :deep(.status) {
  width: 300px;
  justify-content: flex-end;
}
.body {
  display: flex;
  flex: 1;
  min-height: 0;
}
.table {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 0 1 var(--size-table-column);
  min-width: 0;
  padding: 16px 24px 14px;
  background: var(--color-table);
}
.banner-placeholder {
  height: var(--size-banner);
  flex: none;
}
.boardwrap {
  flex: 1;
  min-height: 0;
  display: flex;
}
.boardwrap :deep(.map-board) {
  min-height: 0;
}
.hint {
  margin: 0;
  display: flex;
  justify-content: center;
  gap: 28px;
  font-size: 12px;
  color: var(--color-muted);
}
.side {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 300px;
  min-height: 0;
  padding-top: 16px;
  background: var(--color-side);
  border-left: 1px solid var(--line);
}
.side > :first-child {
  margin: 0 16px;
}
.notice {
  margin: 0;
  font-size: 13px;
  color: var(--color-bone);
}
.compose {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 16px 16px;
  border-top: 1px solid var(--line);
}
.top :deep(.strip) {
  min-width: 0;
  overflow-x: auto;
}
.hint {
  flex-wrap: wrap;
  gap: var(--space-xs) var(--space-xl);
}

/* Compact: the header columns and the side panel give up some width. */
.compact .brand {
  width: auto;
  flex: none;
}
.compact .top {
  gap: var(--space-lg);
}
.compact .top :deep(.status) {
  width: auto;
  flex: none;
}
.compact .side {
  min-width: var(--size-side-compact);
}

/* Stacked: the side panel goes under the map and the body scrolls. */
.stacked {
  height: 100dvh;
}
.stacked .top {
  padding: 0 var(--space-lg);
}
.stacked .body {
  flex-direction: column;
  overflow-y: auto;
}
.stacked .table {
  flex: none;
  padding: var(--space-md) var(--space-lg);
}
.stacked .boardwrap {
  flex: none;
  height: var(--size-map-stacked);
}
.stacked .side {
  flex: none;
  min-width: 0;
  min-height: var(--size-side-stacked);
  border-left: none;
  border-top: var(--size-hairline) solid var(--line);
}
/* The actions stay in reach while the map and the sheet scroll. */
.stacked .compose {
  position: sticky;
  bottom: 0;
  z-index: 1;
  background: var(--color-side);
}
</style>
