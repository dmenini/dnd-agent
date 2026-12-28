import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import FoePopover from '../../../src/components/FoePopover.vue';
import type { Chip } from '../../../src/screen/chips';

const CHIPS: Chip[] = [
  {
    key: 1,
    label: 'Longbow',
    cost: 'action',
    mode: 'advantage',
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
  },
  {
    key: 2,
    label: 'Shortsword',
    cost: 'action',
    mode: null,
    group: 'action',
    tag: null,
    choice: {
      type: 'attack',
      attack: 'shortsword',
      target: 'wolf_1',
      bonus: false,
      reckless: false
    },
    intent: null
  }
];

function mountPopover() {
  return mount(FoePopover, {
    props: { foeName: 'Wolf 1', chips: CHIPS },
    attachTo: document.body
  });
}

it('FoePopover lists a button per chip with its key, cost and mode', () => {
  const wrapper = mountPopover();
  const entries = wrapper.findAll('[data-test="popover-entry"]');
  expect(entries).toHaveLength(2);
  expect(entries[0]!.text()).toContain('1');
  expect(entries[0]!.text()).toContain('Longbow');
  expect(entries[0]!.text()).toContain('action');
  expect(entries[0]!.text()).toContain('advantage');
  expect(entries[1]!.text()).not.toContain('advantage');
  expect(wrapper.text()).toContain('Wolf 1');
  wrapper.unmount();
});

it('FoePopover emits pick with the chip choice on click', async () => {
  const wrapper = mountPopover();
  await wrapper.findAll('[data-test="popover-entry"]')[1]!.trigger('click');
  expect(wrapper.emitted('pick')).toEqual([[CHIPS[1]!.choice]]);
  wrapper.unmount();
});

it('FoePopover emits close on escape', async () => {
  const wrapper = mountPopover();
  await wrapper.find('[data-test="popover-entry"]').trigger('keydown', {
    key: 'Escape'
  });
  expect(wrapper.emitted('close')).toHaveLength(1);
  wrapper.unmount();
});

it('FoePopover focuses the first entry and moves with the arrow keys', async () => {
  const wrapper = mountPopover();
  const entries = wrapper.findAll('[data-test="popover-entry"]');
  expect(document.activeElement).toBe(entries[0]!.element);
  await entries[0]!.trigger('keydown', { key: 'ArrowDown' });
  expect(document.activeElement).toBe(entries[1]!.element);
  await entries[1]!.trigger('keydown', { key: 'ArrowDown' });
  expect(document.activeElement).toBe(entries[1]!.element);
  await entries[1]!.trigger('keydown', { key: 'ArrowUp' });
  expect(document.activeElement).toBe(entries[0]!.element);
  wrapper.unmount();
});
