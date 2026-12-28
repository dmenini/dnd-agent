import { flushPromises, mount } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import type { PartyView } from '../../../src/protocol/protocol';
import MapBoard from '../../../src/components/MapBoard.vue';
import { emptyOverlay, type Overlay } from '../../../src/map/overlay';
import type { Chip } from '../../../src/screen/chips';
import { sfx } from '../../../src/audio/sfx';
import { applyFrame } from '../../../src/map/applyFrame';
import { planGroup } from '../../../src/map/effects/planner';
import type { EffectGroup } from '../../../src/map/effects/types';
import { renderBoard } from '../../../src/map/renderBoard';
import { STRINGS } from '../../../src/strings';
import type { LiveEvents } from '../../../src/stores/GameStore';
import { renderOverlay } from '../../../src/map/renderOverlay';

const pixi = vi.hoisted(() => ({
  init: vi.fn(async () => undefined) as (
    options?: object
  ) => Promise<undefined>,
  destroy: vi.fn(),
  setScale: vi.fn(),
  tickerAdd: vi.fn(),
  tickerRemove: vi.fn()
}));

vi.mock('pixi.js', () => ({
  Application: class {
    stage = { scale: { set: pixi.setScale }, position: { set: vi.fn() } };
    screen = { width: 0, height: 0 };
    resize = vi.fn();
    ticker = { add: pixi.tickerAdd, remove: pixi.tickerRemove, deltaMS: 16 };
    canvas = document.createElement('canvas');
    init = vi.fn(async () => undefined);
    destroy = pixi.destroy;
  }
}));
vi.mock('../../../src/map/renderBoard', () => ({
  renderBoard: vi.fn(() => ({ tokens: new Map(), effects: {} }))
}));
vi.mock('../../../src/audio/sfx', () => ({
  sfx: { play: vi.fn(), stopAll: vi.fn() }
}));
vi.mock('../../../src/map/applyFrame', () => ({ applyFrame: vi.fn() }));
vi.mock('../../../src/map/effects/planner', () => ({ planGroup: vi.fn() }));
vi.mock('../../../src/map/renderOverlay', () => ({ renderOverlay: vi.fn() }));

function makeView(width: number): PartyView {
  return {
    party: 'heroes',
    round: 1,
    turn_order: [],
    debug: false,
    active_actor: null,
    width,
    height: 2,
    walls: [],
    visible_cells: [],
    party_visible_cells: null,
    creatures: [],
    pending: null,
    outcome: null,
    last_seen: []
  } as PartyView;
}

async function mountBoard(view: PartyView | null) {
  const wrapper = mount(MapBoard, { props: { view } });
  await flushPromises();
  return wrapper;
}

it('MapBoard_renders_the_scene_when_the_view_arrives', async () => {
  const wrapper = await mountBoard(null);
  expect(renderBoard).not.toHaveBeenCalled();
  await wrapper.setProps({ view: makeView(5) });
  await flushPromises();
  expect(renderBoard).toHaveBeenCalledTimes(1);
  expect(vi.mocked(renderBoard).mock.calls[0]![1]).toMatchObject({ width: 5 });
});

it('MapBoard_redraws_when_the_view_changes', async () => {
  const wrapper = await mountBoard(makeView(5));
  await wrapper.setProps({ view: makeView(6) });
  await flushPromises();
  const widths = vi.mocked(renderBoard).mock.calls.map((call) => call[1].width);
  expect(widths).toEqual([5, 6]);
});

it('MapBoard_destroys_the_pixi_app_on_unmount', async () => {
  const wrapper = await mountBoard(makeView(5));
  wrapper.unmount();
  expect(pixi.destroy).toHaveBeenCalledTimes(1);
});

it('MapBoard_keeps_a_finite_scale_in_a_zero_width_container', async () => {
  await mountBoard(makeView(5));
  for (const call of pixi.setScale.mock.calls) {
    expect(Number.isFinite(call[0])).toBe(true);
  }
});

it('MapBoard_redraws_the_overlay_when_the_prop_changes', async () => {
  const wrapper = await mountBoard(makeView(5));
  vi.mocked(renderOverlay).mockClear();
  const overlay: Overlay = { ...emptyOverlay, waypoints: [[1, 1]] };
  await wrapper.setProps({ overlay });
  await flushPromises();
  expect(renderOverlay).toHaveBeenCalledTimes(1);
  expect(vi.mocked(renderOverlay).mock.calls[0]![1]).toEqual(overlay);
});

it('MapBoard_draws_the_overlay_again_after_a_new_view', async () => {
  const wrapper = await mountBoard(makeView(5));
  vi.mocked(renderOverlay).mockClear();
  await wrapper.setProps({ view: makeView(6) });
  await flushPromises();
  expect(renderOverlay).toHaveBeenCalledTimes(1);
});

// The mocked app has a zero-size screen, so the board is drawn at scale 1 with no offset.
function pointAtCell(x: number, y: number) {
  return { clientX: 12 + x * 66 + 10, clientY: 12 + y * 66 + 10 };
}

it('MapBoard_emits_hover_with_the_cell_under_the_pointer', async () => {
  const wrapper = await mountBoard(makeView(5));
  const board = wrapper.find('[data-test="map-board"]');
  await board.trigger('pointermove', pointAtCell(2, 1));
  await board.trigger('pointermove', { clientX: 3, clientY: 3 });
  await board.trigger('pointerleave');
  expect(wrapper.emitted('hover')).toEqual([[[2, 1]], [null], [null]]);
});

it('MapBoard_emits_cell_click_with_the_shift_flag', async () => {
  const wrapper = await mountBoard(makeView(5));
  const board = wrapper.find('[data-test="map-board"]');
  await board.trigger('click', { ...pointAtCell(1, 0), shiftKey: true });
  await board.trigger('click', pointAtCell(0, 1));
  expect(wrapper.emitted('cellClick')).toEqual([
    [{ cell: [1, 0], shift: true }],
    [{ cell: [0, 1], shift: false }]
  ]);
});

it('MapBoard_emits_no_click_over_the_padding', async () => {
  const wrapper = await mountBoard(makeView(5));
  await wrapper.find('[data-test="map-board"]').trigger('click', {
    clientX: 2,
    clientY: 2
  });
  expect(wrapper.emitted('cellClick')).toBeUndefined();
});

it('MapBoard_shows_the_label_only_when_given_text', async () => {
  const wrapper = await mountBoard(makeView(5));
  expect(wrapper.find('[data-test="board-label"]').exists()).toBe(false);
  await wrapper.setProps({
    label: '10 ft, click to move',
    overlay: { ...emptyOverlay, hoverCell: [1, 1] }
  });
  expect(wrapper.find('[data-test="board-label"]').text()).toBe(
    '10 ft, click to move'
  );
});

it('MapBoard_forwards_focus_keys_and_popover_events', async () => {
  const wrapper = await mountBoard(makeView(5));
  const board = wrapper.find('[data-test="map-board"]');
  vi.spyOn(wrapper.element, 'matches').mockReturnValue(true);
  await board.trigger('focus');
  await board.trigger('keydown', { key: 'ArrowRight' });
  await board.trigger('blur');
  expect(wrapper.emitted('boardFocus')).toEqual([[true], [false]]);
  expect(wrapper.emitted('boardKey')).toHaveLength(1);
});

it('MapBoard_shows_the_popover_and_forwards_its_events', async () => {
  const wrapper = await mountBoard(makeView(5));
  const chips: Chip[] = [
    {
      key: 1,
      label: 'Longbow',
      cost: 'action',
      mode: null,
      group: 'action',
      tag: null,
      choice: {
        type: 'attack',
        attack: 'longbow',
        target: 'wolf_1',
        bonus: false,
        reckless: false
      },
      intent: null
    }
  ];
  await wrapper.setProps({
    popover: { cell: [1, 1], foeName: 'Wolf 1', chips }
  });
  await wrapper.find('[data-test="popover-entry"]').trigger('click');
  expect(wrapper.emitted('pick')).toEqual([[chips[0]!.choice]]);
  await wrapper.find('[data-test="popover-entry"]').trigger('keydown', {
    key: 'Escape'
  });
  expect(wrapper.emitted('closePopover')).toHaveLength(1);
});

it('MapBoard_ignores_keys_pressed_inside_the_popover', async () => {
  const wrapper = await mountBoard(makeView(5));
  const chips: Chip[] = [
    {
      key: 1,
      label: 'Longbow',
      cost: 'action',
      mode: null,
      group: 'action',
      tag: null,
      choice: {
        type: 'attack',
        attack: 'longbow',
        target: 'wolf_1',
        bonus: false,
        reckless: false
      },
      intent: null
    }
  ];
  await wrapper.setProps({
    popover: { cell: [1, 1], foeName: 'Wolf 1', chips }
  });
  const entry = wrapper.find('[data-test="popover-entry"]');
  await entry.trigger('keydown', { key: 'Enter' });
  await entry.trigger('keydown', { key: 'ArrowDown' });
  expect(wrapper.emitted('boardKey')).toBeUndefined();
});

it('MapBoard_does_not_report_focus_for_a_mouse_click', async () => {
  const wrapper = await mountBoard(makeView(5));
  const board = wrapper.find('[data-test="map-board"]');
  vi.spyOn(wrapper.element, 'matches').mockReturnValue(false);
  await board.trigger('focus');
  expect(wrapper.emitted('boardFocus')).toEqual([[false]]);
});

it('MapBoard_reports_focus_from_the_keyboard', async () => {
  const wrapper = await mountBoard(makeView(5));
  const board = wrapper.find('[data-test="map-board"]');
  vi.spyOn(wrapper.element, 'matches').mockReturnValue(true);
  await board.trigger('focus');
  expect(wrapper.emitted('boardFocus')).toEqual([[true]]);
});

it('MapBoard_takes_focus_back_when_the_popover_closes', async () => {
  const wrapper = mount(MapBoard, {
    props: { view: makeView(5) },
    attachTo: document.body
  });
  await flushPromises();
  const chips: Chip[] = [
    {
      key: 1,
      label: 'Longbow',
      cost: 'action',
      mode: null,
      group: 'action',
      tag: null,
      choice: {
        type: 'attack',
        attack: 'longbow',
        target: 'wolf_1',
        bonus: false,
        reckless: false
      },
      intent: null
    }
  ];
  await wrapper.setProps({
    popover: { cell: [1, 1], foeName: 'Wolf 1', chips }
  });
  expect(document.activeElement).toBe(
    wrapper.find('[data-test="popover-entry"]').element
  );
  await wrapper.setProps({ popover: null });
  await flushPromises();
  expect(document.activeElement).toBe(wrapper.element);
  wrapper.unmount();
});

const BLINK_MS = 400;

function blinkGroup(target: string): EffectGroup {
  return {
    steps: [
      {
        kind: 'blink',
        durationMs: BLINK_MS,
        target,
        at: [1, 1],
        color: 1,
        voice: null
      }
    ],
    starts: {}
  };
}

function liveEntry(seq: number, before: PartyView | null): LiveEvents {
  return { seq, events: [], before };
}

function tickOnce(): void {
  const callback = pixi.tickerAdd.mock.calls.at(-1)![0] as (ticker: {
    deltaMS: number;
  }) => void;
  callback({ deltaMS: 16 });
}

function lastFrameApplied() {
  return vi.mocked(applyFrame).mock.calls.at(-1)![1];
}

it('MapBoard_plans_and_plays_every_new_live_events_entry_in_order', async () => {
  vi.mocked(planGroup).mockClear();
  vi.mocked(planGroup).mockImplementation((events, before) =>
    blinkGroup(`w${before!.round}`)
  );
  vi.mocked(applyFrame).mockClear();
  const wrapper = await mountBoard(makeView(5));
  const first = { ...makeView(5), round: 1 } as PartyView;
  const second = { ...makeView(5), round: 2 } as PartyView;
  await wrapper.setProps({
    liveEvents: [liveEntry(1, first), liveEntry(2, second)]
  });
  expect(vi.mocked(planGroup).mock.calls.map((call) => call[1].round)).toEqual([
    1, 2
  ]);
  tickOnce();
  expect(lastFrameApplied()).not.toBeNull();
  await wrapper.setProps({
    liveEvents: [liveEntry(1, first), liveEntry(2, second), liveEntry(3, first)]
  });
  expect(planGroup).toHaveBeenCalledTimes(3);
});

it('MapBoard_keeps_the_overlay_and_poses_when_the_view_changes_mid_effect', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  vi.mocked(applyFrame).mockClear();
  const wrapper = await mountBoard(makeView(5));
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  tickOnce();
  const frame = lastFrameApplied();
  expect(frame).not.toBeNull();
  vi.mocked(applyFrame).mockClear();
  vi.mocked(renderOverlay).mockClear();
  const handles = { tokens: new Map(), effects: {} };
  vi.mocked(renderBoard).mockReturnValueOnce(handles as never);
  await wrapper.setProps({ view: makeView(6) });
  await flushPromises();
  expect(renderOverlay).toHaveBeenCalledTimes(1);
  expect(vi.mocked(applyFrame)).toHaveBeenCalledWith(handles, frame);
});

it('MapBoard_shows_a_skip_button_only_while_busy_and_skip_applies_a_null_frame', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  const wrapper = await mountBoard(makeView(5));
  expect(wrapper.find('[data-test="skip-effects"]').exists()).toBe(false);
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  const button = wrapper.find('[data-test="skip-effects"]');
  expect(button.text()).toBe(STRINGS.skipEffects);
  vi.mocked(applyFrame).mockClear();
  await button.trigger('click');
  expect(wrapper.emitted('cellClick')).toBeUndefined();
  expect(lastFrameApplied()).toBeNull();
  expect(wrapper.find('[data-test="skip-effects"]').exists()).toBe(false);
});

it('MapBoard_removes_the_ticker_callback_on_unmount', async () => {
  pixi.tickerAdd.mockClear();
  pixi.tickerRemove.mockClear();
  const wrapper = await mountBoard(makeView(5));
  const callback = pixi.tickerAdd.mock.calls[0]![0];
  wrapper.unmount();
  expect(pixi.tickerRemove).toHaveBeenCalledWith(callback);
});

it('MapBoard_ignores_live_events_while_the_view_is_null', async () => {
  vi.mocked(planGroup).mockReset();
  const wrapper = await mountBoard(null);
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  expect(planGroup).not.toHaveBeenCalled();
  await wrapper.setProps({ view: makeView(5) });
  await flushPromises();
  expect(planGroup).not.toHaveBeenCalled();
});

it('MapBoard_stops_the_effects_when_the_ticker_callback_throws', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  const wrapper = await mountBoard(makeView(5));
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  vi.mocked(applyFrame).mockReset();
  const failure = new Error('boom');
  vi.mocked(applyFrame).mockImplementationOnce(() => {
    throw failure;
  });
  const logged = vi.spyOn(console, 'error').mockImplementation(() => undefined);
  tickOnce();
  await flushPromises();
  expect(logged).toHaveBeenCalledWith(expect.any(String), failure);
  logged.mockRestore();
  expect(lastFrameApplied()).toBeNull();
  expect(wrapper.find('[data-test="skip-effects"]').exists()).toBe(false);
});

it('MapBoard_does_not_apply_a_frame_on_an_idle_tick', async () => {
  vi.mocked(planGroup).mockReset();
  await mountBoard(makeView(5));
  vi.mocked(applyFrame).mockClear();
  tickOnce();
  expect(applyFrame).not.toHaveBeenCalled();
});

it('MapBoard_takes_focus_back_when_skip_removes_the_focused_button', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  const wrapper = mount(MapBoard, {
    props: { view: makeView(5) },
    attachTo: document.body
  });
  await flushPromises();
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  const button = wrapper.find('[data-test="skip-effects"]');
  (button.element as HTMLButtonElement).focus();
  expect(document.activeElement).toBe(button.element);
  await button.trigger('click');
  await flushPromises();
  expect(document.activeElement).toBe(wrapper.element);
  wrapper.unmount();
});

it('MapBoard_plays_the_sound_of_a_step_when_it_starts', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  vi.mocked(sfx.play).mockClear();
  const wrapper = await mountBoard(makeView(5));
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  expect(sfx.play).not.toHaveBeenCalled();
  tickOnce();
  expect(sfx.play).toHaveBeenCalledExactlyOnceWith('heal');
  wrapper.unmount();
});

it('MapBoard_skip_stops_the_running_sounds', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  vi.mocked(sfx.stopAll).mockClear();
  const wrapper = await mountBoard(makeView(5));
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  await wrapper.get('[data-test="skip-effects"]').trigger('click');
  expect(sfx.stopAll).toHaveBeenCalledTimes(1);
  wrapper.unmount();
});

it('MapBoard_reports_when_the_effects_start_and_stop', async () => {
  vi.mocked(planGroup).mockReset();
  vi.mocked(planGroup).mockReturnValue(blinkGroup('wolf_1'));
  const wrapper = await mountBoard(makeView(5));
  await wrapper.setProps({ liveEvents: [liveEntry(1, makeView(5))] });
  tickOnce();
  await flushPromises();
  expect(wrapper.emitted('effectsChange')).toEqual([[true]]);
  const callback = pixi.tickerAdd.mock.calls.at(-1)![0] as (ticker: {
    deltaMS: number;
  }) => void;
  callback({ deltaMS: BLINK_MS * 2 });
  await flushPromises();
  expect(wrapper.emitted('effectsChange')).toEqual([[true], [false]]);
  wrapper.unmount();
});
