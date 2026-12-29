import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, expect, it, vi } from 'vitest';
import { defineComponent, type Component } from 'vue';
import GameScreen from '../../../src/pages/GameScreen.vue';
import type { PartyView, PendingChoice } from '../../../src/protocol/protocol';
import { STRINGS } from '../../../src/strings';
import { useGameStore } from '../../../src/stores/GameStore';
import { makeCreature, makeFoe, makeView } from '../factories';

const PENDING = {
  actor: 'aria',
  kind: 'turn',
  options: [
    {
      type: 'move',
      cost: 'movement',
      label: 'Move',
      reachable: {},
      tactics: {}
    },
    { type: 'dodge', cost: 'action', label: 'Dodge' },
    { type: 'end_turn', cost: 'free', label: 'End turn' }
  ]
} as unknown as PendingChoice;

function heroTurnView(): PartyView {
  return makeView({
    active_actor: 'aria',
    turn_order: ['aria', 'wolf_1'],
    creatures: [makeCreature(), makeFoe()],
    pending: PENDING
  });
}

function boardWithSkip() {
  const skipEffects = vi.fn();
  const board = defineComponent({
    name: 'MapBoard',
    props: ['view', 'liveEvents', 'overlay', 'label', 'popover'],
    emits: ['effectsChange'],
    setup(_props, { expose }) {
      expose({ skipEffects });
      return () => null;
    }
  });
  return { board, skipEffects };
}

function setup(
  prepare: (store: ReturnType<typeof useGameStore>) => void = () => undefined,
  boardStub: Component = boardWithSkip().board
) {
  setActivePinia(createPinia());
  const store = useGameStore();
  vi.spyOn(store, 'connect').mockImplementation(() => undefined);
  const newGame = vi
    .spyOn(store, 'newGame')
    .mockImplementation(() => undefined);
  const forgetGame = vi
    .spyOn(store, 'forgetGame')
    .mockImplementation(() => undefined);
  const choose = vi.spyOn(store, 'choose').mockImplementation(() => true);
  prepare(store);
  const wrapper = mount(GameScreen, {
    attachTo: document.body,
    global: { stubs: { MapBoard: boardStub } }
  });
  return { store, wrapper, newGame, forgetGame, choose };
}

function playing(store: ReturnType<typeof useGameStore>): void {
  store.status = 'open';
  store.gameId = 'game-1';
  store.view = heroTurnView();
  store.prompt = { promptId: 4, pending: PENDING };
}

afterEach(() => {
  document.body.innerHTML = '';
});

it('GameScreen_starts_a_game_once_when_the_socket_opens', async () => {
  const { store, newGame } = setup();
  expect(newGame).not.toHaveBeenCalled();
  store.status = 'open';
  await flushPromises();
  store.lastError = null;
  await flushPromises();
  expect(newGame).toHaveBeenCalledTimes(1);
});

it('GameScreen_starts_the_encounter_named_in_the_url_and_drops_the_stored_game', async () => {
  window.history.pushState({}, '', '/?encounter=briar_hollow&seed=3');
  const { store, newGame, forgetGame } = setup();
  expect(forgetGame).toHaveBeenCalledTimes(1);
  expect(window.location.search).toBe('');
  store.status = 'open';
  await flushPromises();
  expect(newGame).toHaveBeenCalledWith('briar_hollow', 3);
});

it('GameScreen_keeps_the_router_history_state_when_it_cleans_the_url', () => {
  window.history.pushState({ position: 5 }, '', '/?encounter=briar_hollow');
  setup();
  expect(window.history.state).toEqual({ position: 5 });
});

it('GameScreen_starts_with_the_seed_alone_over_a_stored_game', async () => {
  window.history.pushState({}, '', '/?seed=7');
  const { store, newGame, forgetGame } = setup();
  store.status = 'open';
  await flushPromises();
  expect(forgetGame).toHaveBeenCalledTimes(1);
  expect(newGame).toHaveBeenCalledWith(undefined, 7);
});

it('GameScreen_new_fight_starts_the_url_encounter_and_seed_again', async () => {
  window.history.pushState({}, '', '/?encounter=briar_hollow&seed=3');
  const { store, wrapper, newGame, forgetGame } = setup(playing);
  store.view = {
    ...heroTurnView(),
    pending: null,
    outcome: { result: 'victory', winner: 'heroes', round: 3 }
  };
  await flushPromises();
  await wrapper.find('[data-test="new-fight"]').trigger('click');
  expect(forgetGame).toHaveBeenCalledTimes(2);
  expect(newGame).toHaveBeenCalledWith('briar_hollow', 3);
});

it('GameScreen_keeps_a_stored_game_when_the_url_names_no_encounter', () => {
  window.history.pushState({}, '', '/');
  const { forgetGame } = setup();
  expect(forgetGame).not.toHaveBeenCalled();
});

it('GameScreen_restarts_after_a_stale_game_id', async () => {
  const { store, newGame, forgetGame } = setup();
  store.gameId = 'old';
  store.status = 'open';
  store.lastError = { code: 'no_game', message: 'no game with id old' };
  await flushPromises();
  expect(forgetGame).toHaveBeenCalledTimes(1);
  expect(newGame).toHaveBeenCalledTimes(1);
});

it('GameScreen_clicking_a_chip_sends_choose_with_its_choice', async () => {
  const { wrapper, choose } = setup(playing);
  await wrapper.find('[data-test="chip"]').trigger('click');
  expect(choose).toHaveBeenCalledWith({ type: 'dodge', bonus: false });
});

it('GameScreen_clicking_end_turn_sends_the_end_turn_choice', async () => {
  const { wrapper, choose } = setup(playing);
  await wrapper.find('[data-test="end-turn"]').trigger('click');
  expect(choose).toHaveBeenCalledWith({ type: 'end_turn', bonus: false });
});

it('GameScreen_pressing_a_number_key_sends_the_matching_choice', () => {
  const { choose } = setup(playing);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: '1' }));
  expect(choose).toHaveBeenCalledWith({ type: 'dodge', bonus: false });
});

it('GameScreen_pressing_e_ends_the_turn', () => {
  const { choose } = setup(playing);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'e' }));
  expect(choose).toHaveBeenCalledWith({ type: 'end_turn', bonus: false });
});

it('GameScreen_ignores_keys_typed_in_a_text_field', () => {
  const { choose } = setup(playing);
  const field = document.createElement('input');
  document.body.appendChild(field);
  field.dispatchEvent(
    new KeyboardEvent('keydown', { key: '1', bubbles: true })
  );
  expect(choose).not.toHaveBeenCalled();
});

it('GameScreen_removes_the_key_listener_on_unmount', () => {
  const { wrapper, choose } = setup(playing);
  wrapper.unmount();
  window.dispatchEvent(new KeyboardEvent('keydown', { key: '1' }));
  expect(choose).not.toHaveBeenCalled();
});

it('GameScreen_offers_no_chips_or_keys_when_the_view_has_no_pending_choice', async () => {
  const { store, wrapper, choose } = setup(playing);
  store.view = { ...heroTurnView(), pending: null };
  await flushPromises();
  expect(wrapper.findAll('[data-test="chip"]')).toHaveLength(0);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: '1' }));
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'e' }));
  expect(choose).not.toHaveBeenCalled();
});

it('GameScreen_restarts_when_the_server_forgets_a_running_game', async () => {
  const { store, newGame, forgetGame } = setup(playing);
  await flushPromises();
  store.lastError = { code: 'no_game', message: 'no game with id game-1' };
  await flushPromises();
  expect(forgetGame).toHaveBeenCalledTimes(1);
  expect(newGame).toHaveBeenCalledTimes(1);
});

it('GameScreen_new_fight_forgets_the_finished_game_and_starts_another', async () => {
  const { store, wrapper, newGame, forgetGame } = setup(playing);
  store.view = {
    ...heroTurnView(),
    pending: null,
    outcome: { result: 'victory', winner: 'heroes', round: 3 }
  };
  await flushPromises();
  await wrapper.find('[data-test="new-fight"]').trigger('click');
  expect(forgetGame).toHaveBeenCalledTimes(1);
  expect(newGame).toHaveBeenCalledTimes(1);
});

it('GameScreen_shows_the_board_hint_when_a_move_is_on_offer', () => {
  const { wrapper } = setup(playing);
  expect(
    wrapper.findAll('[data-test="hint-item"]').map((item) => item.text())
  ).toEqual([...STRINGS.board.hints]);
});

it('GameScreen_passes_the_hover_label_to_the_map', async () => {
  const { wrapper } = setup(playing);
  const map = wrapper.findComponent({ name: 'MapBoard' });
  map.vm.$emit('hover', [0, 0]);
  await flushPromises();
  expect(map.props('label')).toBe(STRINGS.board.outOfReach);
});

it('GameScreen_a_map_click_on_a_square_out_of_reach_sends_nothing', async () => {
  const { wrapper, choose } = setup(playing);
  const map = wrapper.findComponent({ name: 'MapBoard' });
  map.vm.$emit('cellClick', { cell: [0, 0], shift: false });
  await flushPromises();
  expect(choose).not.toHaveBeenCalled();
});

it('GameScreen_escape_does_not_send_a_choice', () => {
  const { choose } = setup(playing);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  expect(choose).not.toHaveBeenCalled();
});

const ATTACK_PENDING = {
  actor: 'aria',
  kind: 'turn',
  options: [
    {
      type: 'move',
      cost: 'movement',
      label: 'Move',
      reachable: {},
      tactics: {}
    },
    {
      type: 'attack',
      cost: 'action',
      label: 'Longsword',
      attack: 'longsword',
      targets: ['wolf_1'],
      modes: {}
    },
    { type: 'end_turn', cost: 'free', label: 'End turn' }
  ]
} as unknown as PendingChoice;

function attacking(store: ReturnType<typeof useGameStore>): void {
  store.status = 'open';
  store.gameId = 'game-1';
  store.view = makeView({
    active_actor: 'aria',
    turn_order: ['aria', 'wolf_1'],
    creatures: [makeCreature(), makeFoe()],
    pending: ATTACK_PENDING
  });
  store.prompt = { promptId: 4, pending: ATTACK_PENDING };
}

async function selectFoe(wrapper: ReturnType<typeof setup>['wrapper']) {
  const map = wrapper.findComponent({ name: 'MapBoard' });
  map.vm.$emit('cellClick', { cell: [2, 1], shift: false });
  await flushPromises();
  return map;
}

it('GameScreen_a_press_outside_the_board_closes_the_popover', async () => {
  const { wrapper } = setup(attacking);
  const map = await selectFoe(wrapper);
  expect(map.props('popover')).not.toBeNull();
  document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
  await flushPromises();
  expect(map.props('popover')).toBeNull();
});

it('GameScreen_a_press_on_the_board_keeps_the_popover', async () => {
  const { wrapper } = setup(attacking);
  const map = await selectFoe(wrapper);
  const board = document.createElement('div');
  board.dataset.test = 'map-board';
  document.body.appendChild(board);
  board.dispatchEvent(new Event('pointerdown', { bubbles: true }));
  await flushPromises();
  expect(map.props('popover')).not.toBeNull();
});

const CAST_PENDING = {
  actor: 'aria',
  kind: 'turn',
  options: [
    { type: 'dodge', cost: 'action', label: 'Dodge' },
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
      range_ft: 120,
      school: 'evocation',
      description: '',
      damage: '1d10 fire',
      heal: null,
      cures: {},
      creature_types: [],
      cure_conditions: [],
      side: 'enemy',
      distinct: false,
      effect: 'damage'
    },
    { type: 'end_turn', cost: 'free', label: 'End turn' }
  ]
} as unknown as PendingChoice;

function casting(store: ReturnType<typeof useGameStore>): void {
  playing(store);
  store.view = { ...heroTurnView(), pending: CAST_PENDING };
  store.prompt = { promptId: 4, pending: CAST_PENDING };
}

it('GameScreen_shows_the_tray_in_place_of_the_chips_during_an_intent', async () => {
  const { wrapper, choose } = setup(casting);
  expect(wrapper.find('[data-test="cast-tray"]').exists()).toBe(false);
  await wrapper.findAll('[data-test="chip"]')[1]!.trigger('click');
  expect(wrapper.find('[data-test="cast-tray"]').exists()).toBe(true);
  expect(wrapper.find('[data-test="chip"]').exists()).toBe(false);
  expect(choose).not.toHaveBeenCalled();
  await wrapper.find('[data-test="tray-confirm"]').trigger('click');
  expect(choose).toHaveBeenCalledWith({
    type: 'cast',
    spell: 'fire_bolt',
    condition: null,
    slot: null,
    targets: ['wolf_1']
  });
});

it('GameScreen_hides_the_chip_tooltip_when_the_pending_choice_changes', async () => {
  const { store, wrapper } = setup(casting);
  await wrapper.findAll('[data-test="chip"]')[1]!.trigger('mouseenter');
  expect(
    wrapper.findComponent({ name: 'ChipTooltip' }).props('model')
  ).not.toBeNull();
  store.view = { ...heroTurnView(), pending: PENDING };
  store.prompt = { promptId: 9, pending: PENDING };
  await flushPromises();
  expect(
    wrapper.findComponent({ name: 'ChipTooltip' }).props('model')
  ).toBeNull();
});

it('Escape_steps_back_before_the_aim_step', async () => {
  const { wrapper } = setup(casting);
  await wrapper.findAll('[data-test="chip"]')[1]!.trigger('click');
  expect(wrapper.find('[data-test="cast-tray"]').exists()).toBe(true);
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
  await flushPromises();
  expect(wrapper.find('[data-test="cast-tray"]').exists()).toBe(false);
  expect(wrapper.find('[data-test="chip"]').exists()).toBe(true);
});

it('Enter_confirms_an_open_intent', async () => {
  const { wrapper, choose } = setup(casting);
  await wrapper.findAll('[data-test="chip"]')[1]!.trigger('click');
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
  expect(choose).toHaveBeenCalledWith({
    type: 'cast',
    spell: 'fire_bolt',
    condition: null,
    slot: null,
    targets: ['wolf_1']
  });
});

it('GameScreen_number_keys_do_nothing_while_an_intent_is_open', async () => {
  const { wrapper, choose } = setup(casting);
  await wrapper.findAll('[data-test="chip"]')[1]!.trigger('click');
  window.dispatchEvent(new KeyboardEvent('keydown', { key: '1' }));
  expect(choose).not.toHaveBeenCalled();
});

it('GameScreen_no_longer_shows_the_unsupported_notice', async () => {
  const aimPending = {
    actor: 'aria',
    kind: 'aim',
    options: [
      {
        type: 'aim',
        cost: 'action',
        label: 'Shatter',
        name: 'Shatter',
        spell: 'shatter',
        slot: 2,
        template: [[0, 0]],
        aims: { '4,4': [] },
        cells: {},
        sculpt_max: 0
      },
      { type: 'cancel', cost: 'free', label: 'Cancel' }
    ]
  } as unknown as PendingChoice;
  const { store, wrapper } = setup(playing);
  store.view = { ...heroTurnView(), pending: aimPending };
  store.prompt = { promptId: 5, pending: aimPending };
  await flushPromises();
  expect(wrapper.find('[data-test="aim-notice"]').exists()).toBe(false);
  expect(wrapper.find('[data-test="cast-tray"]').text()).toContain('Shatter');
});

function boardStub(): HTMLElement {
  const board = document.createElement('div');
  board.setAttribute('data-test', 'map-board');
  board.tabIndex = 0;
  document.body.appendChild(board);
  return board;
}

it('GameScreen_slash_on_the_board_focuses_the_chat_input', () => {
  const { wrapper } = setup(playing);
  const board = boardStub();
  board.focus();
  board.dispatchEvent(
    new KeyboardEvent('keydown', { key: '/', bubbles: true, cancelable: true })
  );
  expect(document.activeElement).toBe(
    wrapper.find('[data-test="chat-field"]').element
  );
});

it('GameScreen_slash_elsewhere_does_not_focus_the_chat_input', () => {
  setup(playing);
  const other = document.createElement('button');
  document.body.appendChild(other);
  other.focus();
  other.dispatchEvent(
    new KeyboardEvent('keydown', { key: '/', bubbles: true, cancelable: true })
  );
  expect(document.activeElement).toBe(other);
});

it('GameScreen_escape_in_the_chat_input_returns_focus_to_the_board', async () => {
  const { wrapper } = setup(playing);
  const board = boardStub();
  const field = wrapper.find('[data-test="chat-field"]');
  (field.element as HTMLElement).focus();
  await field.trigger('keydown', { key: 'Escape' });
  expect(document.activeElement).toBe(board);
});

it('GameScreen_a_typed_line_goes_to_the_store_and_keys_stay_in_the_input', async () => {
  const { store, wrapper, choose } = setup(playing);
  const say = vi.spyOn(store, 'say').mockImplementation(() => true);
  const field = wrapper.find('[data-test="chat-field"]');
  (field.element as HTMLElement).dispatchEvent(
    new KeyboardEvent('keydown', { key: 'e', bubbles: true })
  );
  expect(choose).not.toHaveBeenCalled();
  await field.setValue('hello');
  await field.trigger('keydown', { key: 'Enter' });
  expect(say).toHaveBeenCalledWith('hello');
  expect((field.element as HTMLInputElement).value).toBe('hello');
  store.acceptedSay = { text: 'hello', seq: 1 };
  await flushPromises();
  expect((field.element as HTMLInputElement).value).toBe('');
});

it('GameScreen_question_chips_are_enabled_only_for_the_open_prompt', async () => {
  const question = {
    text: 'Which one?',
    answers: [{ label: 'Goblin', choice: { type: 'dodge', bonus: false } }]
  };
  const { store, wrapper } = setup((target) => {
    playing(target);
    target.log = [
      { type: 'question', question, prompt_id: 3 },
      { type: 'question', question, prompt_id: 4 }
    ] as unknown as typeof target.log;
  });
  await flushPromises();
  const answers = wrapper.findAll('[data-test="answer"]');
  expect((answers[0]!.element as HTMLButtonElement).disabled).toBe(true);
  expect((answers[1]!.element as HTMLButtonElement).disabled).toBe(false);
  const answer = vi.spyOn(store, 'answer').mockImplementation(() => undefined);
  await answers[1]!.trigger('click');
  expect(answer).toHaveBeenCalledWith(question, 0, 4);
});

it('GameScreen_marks_a_line_said_out_of_turn_as_ignored', async () => {
  const { wrapper } = setup((target) => {
    playing(target);
    target.log = [
      { type: 'say', text: 'attack the wolf', ignored: true },
      { type: 'say', text: 'end my turn', ignored: false }
    ] as unknown as typeof target.log;
  });
  await flushPromises();
  const lines = wrapper.findAll('[data-test="say"]');
  expect(lines[0]!.classes()).toContain('ignored');
  expect(lines[0]!.find('[data-test="say-ignored"]').text()).toBe(
    STRINGS.chat.ignored
  );
  expect(lines[1]!.classes()).not.toContain('ignored');
  expect(lines[1]!.find('[data-test="say-ignored"]').exists()).toBe(false);
});

it('GameScreen_holds_the_outcome_banner_until_the_board_effects_end', async () => {
  const { store, wrapper } = setup(playing);
  const map = wrapper.findComponent({ name: 'MapBoard' });
  map.vm.$emit('effectsChange', true);
  store.view = {
    ...heroTurnView(),
    pending: null,
    outcome: { result: 'victory', winner: 'wolves', round: 3 }
  };
  await flushPromises();
  expect(wrapper.find('[data-test="new-fight"]').exists()).toBe(false);
  expect(wrapper.find('[data-test="title"]').text()).not.toBe(
    STRINGS.banner.defeat
  );
  map.vm.$emit('effectsChange', false);
  await flushPromises();
  expect(wrapper.find('[data-test="title"]').text()).toBe(
    STRINGS.banner.defeat
  );
  expect(wrapper.find('[data-test="new-fight"]').exists()).toBe(true);
});

it('GameScreen_sending_a_choice_skips_the_running_effects_first', async () => {
  const { board, skipEffects } = boardWithSkip();
  const { wrapper, choose } = setup(playing, board);
  skipEffects.mockImplementation(() => {
    expect(choose).not.toHaveBeenCalled();
  });
  await wrapper.find('[data-test="end-turn"]').trigger('click');
  expect(skipEffects).toHaveBeenCalledTimes(1);
  expect(choose).toHaveBeenCalledWith({ type: 'end_turn', bonus: false });
});

it('GameScreen_a_chat_line_with_an_open_prompt_skips_the_running_effects', async () => {
  const { board, skipEffects } = boardWithSkip();
  const { store, wrapper } = setup(playing, board);
  const say = vi.spyOn(store, 'say').mockImplementation(() => true);
  wrapper.findComponent({ name: 'ChatInput' }).vm.$emit('send', 'attack');
  expect(skipEffects).toHaveBeenCalledTimes(1);
  expect(say).toHaveBeenCalledWith('attack');
});

it('GameScreen_a_chat_line_with_no_open_prompt_keeps_the_effects_running', async () => {
  const { board, skipEffects } = boardWithSkip();
  const { store, wrapper } = setup((store) => {
    playing(store);
    store.prompt = null;
  }, board);
  vi.spyOn(store, 'say').mockImplementation(() => true);
  wrapper.findComponent({ name: 'ChatInput' }).vm.$emit('send', 'hello');
  expect(skipEffects).not.toHaveBeenCalled();
});

it('GameScreen_a_snapshot_that_closes_the_prompt_does_not_skip_the_effects', async () => {
  const { board, skipEffects } = boardWithSkip();
  const { store } = setup(playing, board);
  store.prompt = null;
  await flushPromises();
  expect(skipEffects).not.toHaveBeenCalled();
});

it('GameScreen_shows_the_summon_notice_and_still_ends_the_turn', async () => {
  const summonPending = {
    actor: 'aria',
    kind: 'turn',
    options: [
      {
        type: 'summon_attack',
        cost: 'bonus_action',
        label: 'Spiritual Weapon: Strike',
        summon: 'aria.spiritual_weapon.1',
        attack: 'strike',
        targets: ['wolf_1'],
        modes: {}
      },
      { type: 'end_turn', cost: 'free', label: 'End turn' }
    ]
  } as unknown as PendingChoice;
  const { store, wrapper, choose } = setup(playing);
  await flushPromises();
  expect(wrapper.find('[data-test="summon-notice"]').exists()).toBe(false);
  store.view = { ...heroTurnView(), pending: summonPending };
  store.prompt = { promptId: 5, pending: summonPending };
  await flushPromises();
  expect(wrapper.find('[data-test="summon-notice"]').text()).toBe(
    STRINGS.summonUnsupported
  );
  await wrapper.find('[data-test="end-turn"]').trigger('click');
  expect(choose).toHaveBeenCalledWith({ type: 'end_turn', bonus: false });
});
