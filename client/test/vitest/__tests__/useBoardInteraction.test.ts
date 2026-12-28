import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { nextTick, reactive, ref } from 'vue';
import type {
  Cell,
  Choice,
  MovePreviewMessage,
  PartyView,
  PendingChoice
} from '../../../src/protocol/protocol';
import { foeChoiceChips } from '../../../src/screen/chips';
import { nameLookup } from '../../../src/screen/creatures';
import { buildChips } from '../../../src/screen/chips';
import { useBoardInteraction } from '../../../src/screen/useBoardInteraction';
import { useCastFlow } from '../../../src/screen/useCastFlow';
import { STRINGS } from '../../../src/strings';
import { makeCreature, makeFoe, makeView } from '../factories';

const REST_MS = 100;
const WIDTH = 6;
const HEIGHT = 4;

function turnPending(kind = 'turn'): PendingChoice {
  return {
    actor: 'aria',
    kind,
    options: [
      {
        type: 'move',
        label: 'Move',
        cost: 'movement',
        reachable: { '1,1': 0, '1,2': 5, '1,3': 10, '0,1': 5 },
        tactics: {
          '1,2': {
            provokes: ['wolf_1'],
            attack_modes: [
              { attack: 'longbow', mode: 'advantage', target: 'wolf_1' }
            ]
          }
        }
      },
      {
        type: 'attack',
        label: 'Longbow',
        cost: 'action',
        attack: 'longbow',
        targets: ['wolf_1'],
        modes: {}
      },
      {
        type: 'attack',
        label: 'Shortsword',
        cost: 'action',
        attack: 'shortsword',
        targets: ['wolf_1'],
        modes: {}
      },
      { type: 'end_turn', label: 'End turn', cost: 'free' }
    ]
  } as unknown as PendingChoice;
}

function makeBoardView(overrides: Partial<PartyView> = {}): PartyView {
  return makeView({
    width: WIDTH,
    height: HEIGHT,
    active_actor: 'aria',
    creatures: [
      makeCreature({ id: 'aria', position: [1, 1] }),
      makeFoe({ id: 'wolf_1', position: [3, 1] })
    ],
    ...overrides
  });
}

function setup(
  options: { kind?: string; view?: PartyView; promptId?: number } = {}
) {
  const view = ref<PartyView | null>(options.view ?? makeBoardView());
  const pending = ref<PendingChoice | null>(turnPending(options.kind));
  const promptId = ref<number | null>(options.promptId ?? 1);
  const nameOf = ref((id: string) => nameLookup(view.value!)(id));
  const foeChips = ref(foeChoiceChips(pending.value));
  const store = reactive({
    movePreview: null as MovePreviewMessage | null,
    previewFailures: 0,
    previewEpoch: 0,
    previewMove: vi.fn(() => true)
  });
  const chosen: Choice[] = [];
  const board = useBoardInteraction({
    view,
    pending,
    promptId,
    foeChips,
    nameOf,
    store,
    choose: (choice) => chosen.push(choice)
  });
  function rest(): void {
    vi.advanceTimersByTime(REST_MS);
  }
  function reply(path: Cell[], feet: number, provokes: string[] = []): void {
    store.movePreview = {
      type: 'move_preview',
      path,
      feet,
      provokes
    } as MovePreviewMessage;
  }
  function failPreview(): void {
    store.previewFailures += 1;
  }
  return {
    board,
    view,
    pending,
    promptId,
    foeChips,
    store,
    chosen,
    rest,
    reply,
    failPreview
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

it('hover over a reachable cell shows the cost label from local data', () => {
  const { board } = setup();
  board.onHover([1, 2]);
  expect(board.label.value).toBe('5 ft, provokes Wolf 1, ends next to Wolf 1');
});

it('hover over a far cell shows out of reach and a click sends nothing', () => {
  const { board, chosen } = setup();
  board.onHover([5, 3]);
  expect(board.label.value).toBe(STRINGS.board.outOfReach);
  board.onCellClick({ cell: [5, 3], shift: false });
  expect(chosen).toEqual([]);
});

it('hover over a wall or a creature shows no label', () => {
  const { board } = setup({ view: makeBoardView({ walls: [[4, 2]] }) });
  board.onHover([4, 2]);
  expect(board.label.value).toBeNull();
  board.onHover([1, 1]);
  expect(board.label.value).toBeNull();
});

it('hover over a foe offers to select it', () => {
  const { board } = setup();
  board.onHover([3, 1]);
  expect(board.label.value).toBe(STRINGS.board.selectFoe('Wolf 1'));
});

it('a click on a reachable cell sends a move choice', () => {
  const { board, chosen } = setup();
  board.onHover([1, 3]);
  board.onCellClick({ cell: [1, 3], shift: false });
  expect(chosen).toEqual([{ type: 'move', to: [1, 3], via: [] }]);
});

it('a click on a foe selects it and sends nothing', () => {
  const { board, chosen } = setup();
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(chosen).toEqual([]);
  expect(board.popover.value?.foeName).toBe('Wolf 1');
  expect(board.popover.value?.chips.map((chip) => chip.label)).toEqual([
    'Longbow',
    'Shortsword'
  ]);
  expect(board.overlay.value.reticles[0]?.state).toBe('selected');
});

it('a popover entry sends the attack choice and closes the popover', () => {
  const { board, chosen } = setup();
  board.onCellClick({ cell: [3, 1], shift: false });
  board.onPick(board.popover.value!.chips[1]!.choice!);
  expect(chosen).toEqual([
    {
      type: 'attack',
      attack: 'shortsword',
      target: 'wolf_1',
      bonus: false,
      reckless: false
    }
  ]);
  expect(board.popover.value).toBeNull();
});

it('shift click adds a waypoint only after an ok preview', () => {
  const { board, rest, reply } = setup();
  board.onHover([1, 2]);
  board.onCellClick({ cell: [1, 2], shift: true });
  expect(board.overlay.value.waypoints).toEqual([]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  expect(board.overlay.value.waypoints).toEqual([[1, 2]]);
});

it('a failed preview blocks the move click', () => {
  const { board, chosen, rest, failPreview } = setup();
  board.onHover([1, 3]);
  rest();
  failPreview();
  board.onCellClick({ cell: [1, 3], shift: false });
  expect(chosen).toEqual([]);
});

it('with waypoints the label waits for the preview reply and then uses its cost', () => {
  const { board, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onHover([1, 3]);
  expect(board.label.value).toBeNull();
  rest();
  reply(
    [
      [1, 2],
      [1, 3]
    ],
    15,
    ['wolf_1']
  );
  expect(board.label.value).toBe('15 ft, provokes Wolf 1');
});

it('the move choice carries the waypoints', () => {
  const { board, chosen, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onHover([1, 3]);
  board.onCellClick({ cell: [1, 3], shift: false });
  expect(chosen).toEqual([{ type: 'move', to: [1, 3], via: [[1, 2]] }]);
});

it('escape clears the waypoints first, then the selection', () => {
  const { board, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onCellClick({ cell: [3, 1], shift: false });
  board.onEscape();
  expect(board.overlay.value.waypoints).toEqual([]);
  expect(board.popover.value).not.toBeNull();
  board.onEscape();
  expect(board.popover.value).toBeNull();
});

it('a click on another square closes the popover', () => {
  const { board } = setup();
  board.onCellClick({ cell: [3, 1], shift: false });
  board.onCellClick({ cell: [5, 3], shift: false });
  expect(board.popover.value).toBeNull();
});

it('a new prompt clears the waypoints and the popover', async () => {
  const { board, promptId, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onCellClick({ cell: [3, 1], shift: false });
  promptId.value = 2;
  await nextTick();
  expect(board.overlay.value.waypoints).toEqual([]);
  expect(board.popover.value).toBeNull();
});

it('a reaction prompt makes the board inert', () => {
  const { board, chosen } = setup({ kind: 'reaction' });
  board.onHover([1, 2]);
  board.onCellClick({ cell: [1, 2], shift: false });
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(board.label.value).toBeNull();
  expect(board.popover.value).toBeNull();
  expect(board.overlay.value.reachCells).toEqual([]);
  expect(chosen).toEqual([]);
  expect(board.hasMove.value).toBe(false);
});

it('a finished fight makes the board inert', () => {
  const { board, chosen } = setup({
    view: makeBoardView({
      outcome: { result: 'victory', round: 2, winner: 'heroes' }
    } as Partial<PartyView>)
  });
  board.onHover([1, 2]);
  board.onCellClick({ cell: [1, 2], shift: false });
  expect(board.label.value).toBeNull();
  expect(chosen).toEqual([]);
});

it('the popover closes when the selected foe stops being a target', async () => {
  const { board, view, foeChips } = setup();
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(board.popover.value).not.toBeNull();
  view.value = makeBoardView({
    creatures: [
      makeCreature({ id: 'aria', position: [1, 1] }),
      makeFoe({ id: 'wolf_1', position: [3, 1], dead: true })
    ]
  });
  foeChips.value = new Map();
  await nextTick();
  expect(board.popover.value).toBeNull();
});

it('an older preview reply never draws for a newer hover', () => {
  const { board, store, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  expect(store.previewMove).toHaveBeenLastCalledWith([1, 2], []);
  board.onHover([1, 3]);
  reply([[1, 2]], 5);
  expect(board.overlay.value.route).toBeNull();
  rest();
  expect(store.previewMove).toHaveBeenLastCalledWith([1, 3], []);
  reply(
    [
      [1, 2],
      [1, 3]
    ],
    10
  );
  expect(board.overlay.value.route?.destination).toEqual([1, 3]);
});

it('only one preview is in flight while the pointer moves fast', () => {
  const { board, store, rest } = setup();
  board.onHover([1, 2]);
  rest();
  board.onHover([1, 3]);
  rest();
  board.onHover([0, 1]);
  rest();
  expect(store.previewMove).toHaveBeenCalledTimes(1);
});

it('arrow keys move the focus and enter moves', () => {
  const { board, chosen } = setup();
  board.onBoardFocus(true);
  const press = (key: string, shiftKey = false) => {
    const event = new KeyboardEvent('keydown', {
      key,
      shiftKey,
      cancelable: true
    });
    board.onBoardKey(event);
    return event;
  };
  expect(press('ArrowDown').defaultPrevented).toBe(true);
  expect(board.overlay.value.focus).toEqual([1, 2]);
  press('ArrowDown');
  press('Enter');
  expect(chosen).toEqual([{ type: 'move', to: [1, 3], via: [] }]);
});

it('a key press shows the focus square after a mouse click took the focus', () => {
  const { board } = setup();
  board.onBoardFocus(false);
  expect(board.overlay.value.focus).toBeNull();
  board.onBoardKey(
    new KeyboardEvent('keydown', { key: 'ArrowDown', cancelable: true })
  );
  expect(board.overlay.value.focus).toEqual([1, 2]);
});

it('a click on the last waypoint moves there without a repeated waypoint', () => {
  const { board, chosen, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onCellClick({ cell: [1, 2], shift: false });
  expect(chosen).toEqual([{ type: 'move', to: [1, 2], via: [] }]);
});

it('enter on a foe under the focus selects it', () => {
  const { board, chosen } = setup();
  board.onBoardFocus(true);
  for (let step = 0; step < 2; step += 1) {
    board.onBoardKey(new KeyboardEvent('keydown', { key: 'ArrowRight' }));
  }
  board.onBoardKey(new KeyboardEvent('keydown', { key: 'Enter' }));
  expect(board.popover.value?.foeName).toBe('Wolf 1');
  expect(chosen).toEqual([]);
});

it('other keys are ignored by the board', () => {
  const { board, chosen } = setup();
  const event = new KeyboardEvent('keydown', { key: '1', cancelable: true });
  board.onBoardKey(event);
  expect(event.defaultPrevented).toBe(false);
  expect(chosen).toEqual([]);
});

it('closing the popover keeps the waypoints', () => {
  const { board, rest, reply } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onCellClick({ cell: [3, 1], shift: false });
  board.onClosePopover();
  expect(board.popover.value).toBeNull();
  expect(board.overlay.value.waypoints).toEqual([[1, 2]]);
});

it('with waypoints a failed preview reads out of reach', () => {
  const { board, rest, reply, failPreview } = setup();
  board.onHover([1, 2]);
  rest();
  reply([[1, 2]], 5);
  board.onCellClick({ cell: [1, 2], shift: true });
  board.onHover([1, 3]);
  rest();
  failPreview();
  expect(board.label.value).toBe(STRINGS.board.outOfReach);
});

it('a lost connection frees the preview queue for the next hover', async () => {
  const { board, store, rest } = setup();
  board.onHover([1, 2]);
  rest();
  expect(store.previewMove).toHaveBeenCalledTimes(1);
  store.previewEpoch += 1;
  await nextTick();
  board.onHover([1, 3]);
  rest();
  expect(store.previewMove).toHaveBeenCalledTimes(2);
});

it('a reconnect asks again for the route under a resting pointer', async () => {
  const { board, store, rest } = setup();
  board.onHover([1, 2]);
  rest();
  expect(store.previewMove).toHaveBeenCalledTimes(1);
  store.previewEpoch += 1;
  await nextTick();
  rest();
  expect(store.previewMove).toHaveBeenCalledTimes(2);
});

it('a pointer resting inside one square does not restart the rest delay', () => {
  const { board, store } = setup();
  board.onHover([1, 2]);
  vi.advanceTimersByTime(REST_MS * 0.6);
  board.onHover([1, 2]);
  vi.advanceTimersByTime(REST_MS * 0.6);
  expect(store.previewMove).toHaveBeenCalledTimes(1);
});

function castSetup(castOverrides: object = {}) {
  const pending = ref<PendingChoice | null>({
    actor: 'aria',
    kind: 'turn',
    options: [
      {
        type: 'move',
        label: 'Move',
        cost: 'movement',
        reachable: { '1,1': 0, '1,2': 5 },
        tactics: {}
      },
      {
        type: 'cast',
        cost: 'action',
        label: 'Cast Fire Bolt',
        name: 'Fire Bolt',
        spell: 'fire_bolt',
        level: 0,
        slots: [],
        target: 'creature',
        targets: ['wolf_1'],
        count: {},
        shape: null,
        size_ft: null,
        range_ft: 15,
        school: 'evocation',
        description: '',
        damage: '1d10 fire',
        cures: {},
        creature_types: [],
        cure_conditions: [],
        side: 'enemy',
        distinct: false,
        effect: 'damage',
        heal: null,
        ...castOverrides
      }
    ]
  } as unknown as PendingChoice);
  const view = ref<PartyView | null>(
    makeBoardView({
      creatures: [
        makeCreature({ id: 'aria', position: [1, 1] }),
        makeFoe({ id: 'wolf_1', position: [3, 1] }),
        makeFoe({ id: 'wolf_2', name: 'Wolf 2', position: [5, 3] })
      ]
    })
  );
  const promptId = ref<number | null>(1);
  const nameOf = ref((id: string) => nameLookup(view.value!)(id));
  const chosen: Choice[] = [];
  const choose = (choice: Choice) => {
    chosen.push(choice);
    return true;
  };
  const cast = useCastFlow({ view, pending, promptId, nameOf, choose });
  const board = useBoardInteraction({
    view,
    pending,
    promptId,
    foeChips: ref(foeChoiceChips(pending.value)),
    nameOf,
    store: reactive({
      movePreview: null,
      previewFailures: 0,
      previewEpoch: 0,
      previewMove: vi.fn(() => true)
    }),
    choose,
    cast
  });
  cast.begin(buildChips(pending.value, nameOf.value, false)[0]!);
  return { board, cast, chosen };
}

it('while_casting_a_click_on_a_square_does_not_move', () => {
  const { board, chosen } = castSetup();
  board.onCellClick({ cell: [1, 2], shift: false });
  expect(chosen).toEqual([]);
});

it('while_casting_a_click_picks_a_legal_foe_and_a_right_click_drops_it', () => {
  const { board, cast } = castSetup();
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(cast.state.value?.targets).toEqual(['wolf_1']);
  board.onCellContext([3, 1]);
  expect(cast.state.value?.targets).toEqual([]);
  board.onCellClick({ cell: [5, 3], shift: false });
  expect(cast.state.value?.targets).toEqual([]);
});

it('while_casting_only_legal_foes_get_a_reticle_and_far_foes_say_why', () => {
  const { board } = castSetup();
  expect(board.overlay.value.reticles.map((reticle) => reticle.id)).toEqual([
    'wolf_1'
  ]);
  board.onHover([5, 3]);
  expect(board.label.value).toBe('Out of range: 20 ft of 15');
});

it('while_casting_escape_closes_the_intent', () => {
  const { board, cast } = castSetup();
  board.onEscape();
  expect(cast.mode.value).toBe('idle');
});

it('while_aiming_enter_on_the_board_confirms_when_the_focus_is_not_a_legal_cell', () => {
  const pending = ref<PendingChoice | null>({
    actor: 'aria',
    kind: 'aim',
    options: [
      {
        type: 'aim',
        cost: 'action',
        label: 'Shatter',
        spell: 'shatter',
        slot: 2,
        template: [[0, 0]],
        aims: { '3,1': [] },
        cells: {},
        sculpt_max: 0
      },
      { type: 'cancel', cost: 'free', label: 'Cancel' }
    ]
  } as unknown as PendingChoice);
  const view = ref<PartyView | null>(makeBoardView());
  const promptId = ref<number | null>(1);
  const nameOf = ref((id: string) => id);
  const chosen: Choice[] = [];
  const choose = (choice: Choice) => {
    chosen.push(choice);
    return true;
  };
  const cast = useCastFlow({ view, pending, promptId, nameOf, choose });
  const board = useBoardInteraction({
    view,
    pending,
    promptId,
    foeChips: ref(new Map()),
    nameOf,
    store: reactive({
      movePreview: null,
      previewFailures: 0,
      previewEpoch: 0,
      previewMove: vi.fn(() => true)
    }),
    choose,
    cast
  });
  const press = () =>
    board.onBoardKey({
      key: 'Enter',
      shiftKey: false,
      preventDefault: () => undefined
    } as KeyboardEvent);
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(cast.aim.value.at).toEqual([3, 1]);
  press();
  expect(chosen).toEqual([{ type: 'aim', at: [3, 1], sculpt: [] }]);
});

it('while_casting_enter_on_a_picked_foe_confirms_when_the_count_is_exact', () => {
  const { board, chosen } = castSetup();
  const press = (key: string) =>
    board.onBoardKey({
      key,
      shiftKey: false,
      preventDefault: () => undefined
    } as KeyboardEvent);
  press('ArrowRight');
  press('ArrowRight');
  press('Enter');
  expect(chosen).toEqual([
    {
      type: 'cast',
      spell: 'fire_bolt',
      slot: null,
      targets: ['wolf_1'],
      condition: null
    }
  ]);
});

function aimBoardSetup(sculptMax: number) {
  const pending = ref<PendingChoice | null>({
    actor: 'aria',
    kind: 'aim',
    options: [
      {
        type: 'aim',
        cost: 'action',
        label: 'Shatter',
        spell: 'shatter',
        slot: 2,
        template: [[0, 0]],
        aims: { '3,1': [] },
        cells: {},
        sculpt_max: sculptMax
      },
      { type: 'cancel', cost: 'free', label: 'Cancel' }
    ]
  } as unknown as PendingChoice);
  const view = ref<PartyView | null>(
    makeBoardView({
      creatures: [
        makeCreature({ id: 'aria', position: [1, 1] }),
        makeCreature({ id: 'bram', name: 'Bram', position: [3, 1] })
      ]
    })
  );
  const promptId = ref<number | null>(1);
  const nameOf = ref((id: string) => id);
  const chosen: Choice[] = [];
  const choose = (choice: Choice) => {
    chosen.push(choice);
    return true;
  };
  const cast = useCastFlow({ view, pending, promptId, nameOf, choose });
  const board = useBoardInteraction({
    view,
    pending,
    promptId,
    foeChips: ref(new Map()),
    nameOf,
    store: reactive({
      movePreview: null,
      previewFailures: 0,
      previewEpoch: 0,
      previewMove: vi.fn(() => true)
    }),
    choose,
    cast
  });
  return { board, cast, chosen };
}

it('right_click_on_an_ally_in_the_pinned_area_toggles_protect', () => {
  const { board, cast } = aimBoardSetup(1);
  board.onCellClick({ cell: [3, 1], shift: false });
  board.onCellContext([3, 1]);
  expect(cast.aim.value.sculpt).toEqual(['bram']);
  board.onCellContext([3, 1]);
  expect(cast.aim.value.sculpt).toEqual([]);
});

it('a_plain_click_on_a_pinned_cell_with_an_ally_confirms_the_aim', () => {
  const { board, chosen } = aimBoardSetup(1);
  board.onCellClick({ cell: [3, 1], shift: false });
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(chosen).toEqual([{ type: 'aim', at: [3, 1], sculpt: [] }]);
});

it('while_casting_enter_on_an_unpicked_foe_confirms_when_all_darts_are_placed', () => {
  const { board, cast, chosen } = castSetup({
    spell: 'magic_missile',
    level: 1,
    slots: [1],
    target: 'creatures',
    targets: ['wolf_1', 'wolf_2'],
    count: { 1: 2 }
  });
  const press = (key: string) =>
    board.onBoardKey({
      key,
      shiftKey: false,
      preventDefault: () => undefined
    } as KeyboardEvent);
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(cast.state.value?.slot).toBe(1);
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(cast.state.value?.targets).toEqual(['wolf_1', 'wolf_1']);
  for (const key of ['ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowRight']) {
    press(key);
  }
  press('ArrowDown');
  press('ArrowDown');
  press('Enter');
  expect(chosen.length).toBe(1);
});

const BLESS = {
  spell: 'bless',
  name: 'Bless',
  label: 'Cast Bless',
  level: 1,
  slots: [1],
  target: 'creatures',
  distinct: true,
  side: 'ally',
  effect: 'buff',
  count: { 1: 3 },
  targets: ['aria', 'wolf_1', 'wolf_2'],
  range_ft: 60,
  damage: null
};

function pressKey(board: ReturnType<typeof castSetup>['board'], key: string) {
  board.onBoardKey({
    key,
    shiftKey: false,
    preventDefault: () => undefined
  } as KeyboardEvent);
}

it('while_casting_a_distinct_spell_enter_on_a_picked_target_casts_with_one_pick', () => {
  const { board, chosen } = castSetup(BLESS);
  board.onCellClick({ cell: [3, 1], shift: false });
  pressKey(board, 'ArrowRight');
  pressKey(board, 'ArrowRight');
  pressKey(board, 'Enter');
  expect(chosen).toEqual([
    {
      type: 'cast',
      spell: 'bless',
      slot: 1,
      targets: ['wolf_1'],
      condition: null
    }
  ]);
});

it('while_casting_a_distinct_spell_enter_on_a_new_target_picks_it', () => {
  const { board, chosen, cast } = castSetup(BLESS);
  board.onCellClick({ cell: [3, 1], shift: false });
  pressKey(board, 'ArrowDown');
  pressKey(board, 'ArrowDown');
  pressKey(board, 'ArrowDown');
  pressKey(board, 'ArrowRight');
  pressKey(board, 'ArrowRight');
  pressKey(board, 'ArrowRight');
  pressKey(board, 'ArrowRight');
  pressKey(board, 'Enter');
  expect(chosen).toEqual([]);
  expect(cast.state.value?.targets).toEqual(['wolf_1', 'wolf_2']);
});

it('hover_label_on_a_distinct_spell_never_talks_about_darts', () => {
  const { board } = castSetup(BLESS);
  board.onHover([3, 1]);
  expect(board.label.value).toBe('Click to pick');
  board.onCellClick({ cell: [3, 1], shift: false });
  expect(board.label.value).toBe('Click to remove');
});

it('hover_label_keeps_the_dart_text_for_a_repeating_spell', () => {
  const { board } = castSetup({
    ...BLESS,
    spell: 'magic_missile',
    distinct: false,
    effect: 'damage'
  });
  board.onHover([3, 1]);
  expect(board.label.value).toBe('Click to add a dart');
});
