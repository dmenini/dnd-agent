import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import ActionChips from '../../../src/components/ActionChips.vue';
import type { Chip } from '../../../src/screen/chips';

const CHIPS: Chip[] = [
  {
    key: 1,
    label: 'Longsword · Wolf 1',
    cost: 'action',
    mode: 'advantage',
    choice: {
      type: 'attack',
      attack: 'longsword',
      target: 'wolf_1',
      bonus: false,
      reckless: false
    }
  },
  {
    key: null,
    label: 'Dodge',
    cost: 'action',
    mode: null,
    choice: { type: 'dodge' }
  }
];

it('ActionChips_emits_pick_with_the_chip_choice_on_click', async () => {
  const wrapper = mount(ActionChips, { props: { chips: CHIPS } });
  await wrapper.findAll('[data-test="chip"]')[0]!.trigger('click');
  expect(wrapper.emitted('pick')).toEqual([[CHIPS[0]!.choice]]);
});

it('ActionChips_shows_the_key_the_cost_and_the_mode', () => {
  const wrapper = mount(ActionChips, { props: { chips: CHIPS } });
  const first = wrapper.findAll('[data-test="chip"]')[0]!;
  expect(first.text()).toContain('1');
  expect(first.text()).toContain('Longsword · Wolf 1');
  expect(first.text()).toContain('action');
  expect(first.text()).toContain('advantage');
  expect(wrapper.findAll('kbd')).toHaveLength(1);
});

it('ActionChips_renders_nothing_for_an_empty_list', () => {
  const wrapper = mount(ActionChips, { props: { chips: [] } });
  expect(wrapper.findAll('[data-test="chip"]')).toHaveLength(0);
});
