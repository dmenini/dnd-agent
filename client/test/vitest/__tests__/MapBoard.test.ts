import { flushPromises, mount } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import type { PartyView } from '../../../src/protocol/protocol';
import MapBoard from '../../../src/components/MapBoard.vue';
import { emptyOverlay, type Overlay } from '../../../src/map/overlay';
import { renderBoard } from '../../../src/map/renderBoard';
import { renderOverlay } from '../../../src/map/renderOverlay';

const pixi = vi.hoisted(() => ({
  init: vi.fn(async () => undefined) as (
    options?: object
  ) => Promise<undefined>,
  destroy: vi.fn(),
  setScale: vi.fn()
}));

vi.mock('pixi.js', () => ({
  Application: class {
    stage = { scale: { set: pixi.setScale }, position: { set: vi.fn() } };
    screen = { width: 0, height: 0 };
    resize = vi.fn();
    canvas = document.createElement('canvas');
    init = vi.fn(async () => undefined);
    destroy = pixi.destroy;
  }
}));
vi.mock('../../../src/map/renderBoard', () => ({ renderBoard: vi.fn() }));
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
