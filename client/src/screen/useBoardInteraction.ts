import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue';
import type { BoardPopover } from '../components/MapBoard.vue';
import {
  emptyState,
  moveFocus,
  pressEscape,
  pruneSelection,
  resolveClick,
  routeVia,
  type InteractionState,
  type PreviewStatus
} from '../map/interactionState';
import { buildOverlay, emptyOverlay, type Overlay } from '../map/overlay';
import { cellVerdict, moveContext, verdictText } from '../map/reach';
import {
  createPreviewQueue,
  previewKey,
  type PreviewRequest
} from '../map/routePreview';
import { foeTargets } from '../map/targets';
import type {
  Cell,
  Choice,
  MovePreviewMessage,
  PartyView,
  PendingChoice
} from '../protocol/protocol';
import { STRINGS } from '../strings';
import type { Chip } from './chips';

/** The part of the game store the board needs. */
export interface BoardStore {
  movePreview: MovePreviewMessage | null;
  previewFailures: number;
  previewEpoch: number;
  previewMove(to: Cell, via: Cell[]): boolean;
}

interface PreviewRecord {
  key: string;
  reply: MovePreviewMessage | null;
}

const ARROW_STEPS: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1]
};

function sameCell(first: Cell, second: Cell): boolean {
  return first[0] === second[0] && first[1] === second[1];
}

/** Mouse and keyboard play on the board: the model behind hover, click, focus, route preview and the foe popover. */
export function useBoardInteraction(input: {
  view: Ref<PartyView | null>;
  pending: Ref<PendingChoice | null>;
  promptId: Ref<number | null>;
  foeChips: Ref<Map<string, Chip[]>>;
  nameOf: Ref<(creatureId: string) => string>;
  store: BoardStore;
  choose: (choice: Choice) => void;
}) {
  const { view, pending, promptId, foeChips, nameOf, store } = input;
  const state = ref<InteractionState>(emptyState(null));
  const boardFocused = ref(false);
  const record = ref<PreviewRecord | null>(null);

  const active = computed(
    () =>
      view.value !== null &&
      pending.value !== null &&
      pending.value.kind === 'turn' &&
      view.value.outcome == null
  );
  const context = computed(() =>
    active.value ? moveContext(pending.value) : null
  );
  const targets = computed(() =>
    active.value && view.value ? foeTargets(view.value, foeChips.value) : []
  );
  const heroCell = computed<Cell | null>(
    () =>
      view.value?.creatures.find(
        (creature) => creature.id === pending.value?.actor
      )?.position ?? null
  );
  const hoveredCell = computed<Cell | null>(
    () => state.value.hover ?? (boardFocused.value ? state.value.focus : null)
  );
  const wanted = computed<PreviewRequest | null>(() => {
    const cell = hoveredCell.value;
    if (!active.value || !view.value || cell === null) {
      return null;
    }
    const verdict = cellVerdict(cell, context.value, view.value);
    return verdict.kind === 'reach'
      ? { to: cell, via: routeVia(cell, state.value.waypoints) }
      : null;
  });

  const queue = createPreviewQueue({
    send: (request) => store.previewMove(request.to, request.via)
  });
  onBeforeUnmount(() => queue.reset());

  // Watch the request's key, not the object: a pointer resting in one square must not restart the rest delay.
  watch(
    () => (wanted.value === null ? null : previewKey(wanted.value)),
    () => queue.want(wanted.value),
    { flush: 'sync' }
  );
  watch(
    () => store.previewEpoch,
    () => {
      queue.abort();
      record.value = null;
      queue.want(wanted.value);
    },
    { flush: 'sync' }
  );
  watch(
    () => store.movePreview,
    (reply) => {
      const answered = queue.settle();
      if (answered !== null && reply) {
        record.value = { key: previewKey(answered), reply };
      }
    },
    { flush: 'sync' }
  );
  watch(
    () => store.previewFailures,
    () => {
      const answered = queue.settle();
      if (answered !== null) {
        record.value = { key: previewKey(answered), reply: null };
      }
    },
    { flush: 'sync' }
  );

  function resetForPrompt(): void {
    state.value = emptyState(heroCell.value);
    queue.reset();
    record.value = null;
  }

  watch(promptId, resetForPrompt, { immediate: true });
  watch(targets, (current) => {
    state.value = pruneSelection(state.value, current);
  });

  function statusFor(request: PreviewRequest): PreviewStatus {
    if (record.value === null || record.value.key !== previewKey(request)) {
      return 'none';
    }
    return record.value.reply === null ? 'failed' : 'ok';
  }

  const route = computed(() => {
    const current = wanted.value;
    return current !== null && statusFor(current) === 'ok'
      ? record.value!.reply
      : null;
  });

  const overlay = computed<Overlay>(() =>
    active.value && view.value
      ? buildOverlay({
          view: view.value,
          context: context.value,
          targets: targets.value,
          state: state.value,
          route: route.value,
          boardFocused: boardFocused.value
        })
      : emptyOverlay
  );

  const label = computed<string | null>(() => {
    const cell = hoveredCell.value;
    if (!active.value || !view.value || cell === null) {
      return null;
    }
    const foe = targets.value.find((target) => sameCell(target.cell, cell));
    if (foe) {
      return STRINGS.board.selectFoe(nameOf.value(foe.id));
    }
    const verdict = cellVerdict(cell, context.value, view.value);
    if (verdict.kind !== 'reach' || state.value.waypoints.length === 0) {
      return verdictText(verdict, nameOf.value);
    }
    // The server prices a route with waypoints; the local numbers describe the direct route only.
    const current = wanted.value;
    const status = current === null ? 'none' : statusFor(current);
    if (status === 'failed') {
      return STRINGS.board.outOfReach;
    }
    const reply = status === 'ok' ? record.value!.reply : null;
    return reply
      ? verdictText(
          {
            kind: 'reach',
            feet: reply.feet,
            provokes: reply.provokes,
            endsNextTo: verdict.endsNextTo
          },
          nameOf.value
        )
      : null;
  });

  const popover = computed<BoardPopover | null>(() => {
    const foe = targets.value.find(
      (target) => target.id === state.value.selectedFoe
    );
    return foe
      ? { cell: foe.cell, foeName: nameOf.value(foe.id), chips: foe.chips }
      : null;
  });

  const hasMove = computed(() => context.value !== null);

  function send(choice: Choice): void {
    input.choose(choice);
    resetForPrompt();
  }

  function onHover(cell: Cell | null): void {
    const current = state.value.hover;
    if (
      current === cell ||
      (current !== null && cell !== null && sameCell(current, cell))
    ) {
      return;
    }
    state.value = { ...state.value, hover: active.value ? cell : null };
  }

  function onCellClick(payload: { cell: Cell; shift: boolean }): void {
    if (!view.value) {
      return;
    }
    const { cell, shift } = payload;
    const outcome = resolveClick({
      cell,
      shift,
      verdict: cellVerdict(cell, context.value, view.value),
      foeAtCell:
        targets.value.find((target) => sameCell(target.cell, cell)) ?? null,
      state: state.value,
      previewStatus: statusFor({
        to: cell,
        via: routeVia(cell, state.value.waypoints)
      }),
      active: active.value
    });
    switch (outcome.type) {
      case 'move':
        send({ type: 'move', to: outcome.to, via: outcome.via } as Choice);
        return;
      case 'waypoint':
        state.value = {
          ...state.value,
          waypoints: [...state.value.waypoints, outcome.cell]
        };
        return;
      case 'select':
        state.value = { ...state.value, selectedFoe: outcome.foe };
        return;
      case 'none':
        if (active.value) {
          state.value = { ...state.value, selectedFoe: null };
        }
    }
  }

  function onBoardKey(event: KeyboardEvent): void {
    if (!active.value || !view.value) {
      return;
    }
    const step = ARROW_STEPS[event.key];
    if (step || event.key === 'Enter') {
      // A key press on the board shows the focus square, also after a mouse click took the focus.
      boardFocused.value = true;
    }
    if (step) {
      event.preventDefault();
      state.value = {
        ...moveFocus(
          state.value,
          step[0],
          step[1],
          view.value.width,
          view.value.height
        ),
        hover: null
      };
    } else if (event.key === 'Enter' && state.value.focus !== null) {
      event.preventDefault();
      onCellClick({ cell: state.value.focus, shift: event.shiftKey });
    }
  }

  return {
    overlay,
    label,
    popover,
    hasMove,
    onHover,
    onCellClick,
    onBoardKey,
    onBoardFocus: (focused: boolean) => {
      boardFocused.value = focused;
    },
    onPick: send,
    onClosePopover: () => {
      state.value = { ...state.value, selectedFoe: null };
    },
    onEscape: () => {
      state.value = pressEscape(state.value);
    }
  };
}
