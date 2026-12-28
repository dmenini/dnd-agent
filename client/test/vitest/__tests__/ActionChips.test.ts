import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import ActionChips from '../../../src/components/ActionChips.vue';
import type { Chip } from '../../../src/screen/chips';

const CHIPS: Chip[] = [
  {
    key: 1,
    label: 'Longsword',
    cost: 'action',
    mode: 'advantage',
    group: 'action',
    tag: null,
    choice: {
      type: 'attack',
      attack: 'longsword',
      target: 'wolf_1',
      bonus: false,
      reckless: false
    },
    intent: null
  },
  {
    key: null,
    label: 'Dodge',
    cost: 'action',
    mode: null,
    group: 'action',
    tag: null,
    choice: { type: 'dodge', cost: 'action' },
    intent: null
  }
];

it('ActionChips_emits_pick_with_the_chip_on_click', async () => {
  const wrapper = mount(ActionChips, { props: { chips: CHIPS } });
  await wrapper.findAll('[data-test="chip"]')[0]!.trigger('click');
  expect(wrapper.emitted('pick')).toEqual([[CHIPS[0]]]);
});

it('ActionChips_shows_the_key_the_cost_and_the_mode', () => {
  const wrapper = mount(ActionChips, { props: { chips: CHIPS } });
  const first = wrapper.findAll('[data-test="chip"]')[0]!;
  expect(first.text()).toContain('1');
  expect(first.text()).toContain('Longsword');
  expect(first.text()).toContain('action');
  expect(first.text()).toContain('advantage');
  expect(wrapper.findAll('kbd')).toHaveLength(1);
});

it('ActionChips_renders_nothing_for_an_empty_list', () => {
  const wrapper = mount(ActionChips, { props: { chips: [] } });
  expect(wrapper.findAll('[data-test="chip"]')).toHaveLength(0);
});

it('ActionChips_groups_spells_in_a_grid_with_their_level_tag', () => {
  const spell: Chip = {
    key: 3,
    label: 'Fire Bolt',
    cost: '',
    mode: null,
    group: 'spell',
    tag: 'cantrip',
    choice: null,
    intent: null
  };
  const wrapper = mount(ActionChips, { props: { chips: [...CHIPS, spell] } });
  const grid = wrapper.find('.grid');
  expect(grid.text()).toContain('Fire Bolt');
  expect(grid.text()).toContain('cantrip');
  expect(wrapper.findAll('.heading').map((heading) => heading.text())).toEqual([
    'Actions',
    'Spells'
  ]);
});

it('ActionChips_emits_hover_with_the_chip_on_enter_and_null_on_leave', async () => {
  const wrapper = mount(ActionChips, { props: { chips: CHIPS } });
  const first = wrapper.findAll('[data-test="chip"]')[0]!;
  await first.trigger('mouseenter');
  await first.trigger('mouseleave');
  await first.trigger('focus');
  expect(wrapper.emitted('hover')!.map((args) => args[0])).toEqual([
    CHIPS[0],
    null,
    CHIPS[0]
  ]);
});
