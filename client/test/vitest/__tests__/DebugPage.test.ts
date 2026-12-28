import { mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { expect, it, vi } from 'vitest';
import type { PendingChoice } from '../../../src/protocol/protocol';
import DebugPage from '../../../src/pages/DebugPage.vue';
import { useGameStore } from '../../../src/stores/GameStore';

const PENDING = {
  actor: 'hero',
  kind: 'turn',
  options: [
    { type: 'dodge', cost: 'action', label: 'Dodge' },
    { type: 'end_turn', cost: 'free', label: 'End turn' }
  ]
} as unknown as PendingChoice;

function setup() {
  setActivePinia(createPinia());
  const store = useGameStore();
  store.prompt = { promptId: 7, pending: PENDING };
  const chooseSpy = vi.spyOn(store, 'choose').mockImplementation(() => true);
  vi.spyOn(store, 'connect').mockImplementation(() => undefined);
  const wrapper = mount(DebugPage);
  return { wrapper, chooseSpy };
}

it('renders one button per option of the prompt', () => {
  const { wrapper } = setup();
  const labels = wrapper
    .findAll('[data-test="option"]')
    .map((button) => button.text());
  expect(labels).toEqual(['Dodge', 'End turn']);
});

it('clicking an option calls choose with the built choice', async () => {
  const { wrapper, chooseSpy } = setup();
  await wrapper.findAll('[data-test="option"]')[1]!.trigger('click');
  expect(chooseSpy).toHaveBeenCalledWith({ type: 'end_turn', cost: 'action' });
});

it('does not offer an option that cannot be built into a choice', () => {
  setActivePinia(createPinia());
  const store = useGameStore();
  store.prompt = {
    promptId: 1,
    pending: {
      actor: 'hero',
      kind: 'turn',
      options: [
        {
          type: 'move',
          cost: 'movement',
          label: 'Move',
          reachable: {},
          tactics: {}
        }
      ]
    } as unknown as PendingChoice
  };
  vi.spyOn(store, 'connect').mockImplementation(() => undefined);
  const wrapper = mount(DebugPage);
  const button = wrapper.find('[data-test="option"]');
  expect(button.attributes('disabled')).toBeDefined();
});
