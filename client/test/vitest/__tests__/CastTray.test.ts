import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import CastTray from '../../../src/components/CastTray.vue';
import type { TrayModel } from '../../../src/screen/tray';

const MODEL: TrayModel = {
  title: 'Magic Missile',
  steps: [
    { name: 'Level 1', status: 'done' },
    { name: 'Targets 2 of 3', status: 'current' },
    { name: 'Cast', status: 'later' }
  ],
  facts: ['Level 1'],
  slots: null,
  picks: [{ id: 'wolf_1', label: 'Wolf 1' }],
  conditions: null,
  confirm: { label: 'Cast Magic Missile', enabled: true },
  backLabel: 'Back',
  sculpt: null
};

it('CastTray_emits_confirm_on_enter_button', async () => {
  const wrapper = mount(CastTray, { props: { model: MODEL } });
  await wrapper.get('[data-test="tray-confirm"]').trigger('click');
  expect(wrapper.emitted('confirm')).toHaveLength(1);
  expect(wrapper.get('[data-test="tray-confirm"]').text()).toContain('Enter');
});

it('CastTray_shows_steps_as_tags_with_a_check_on_done', () => {
  const wrapper = mount(CastTray, { props: { model: MODEL } });
  const steps = wrapper.findAll('[data-test="tray-step"]');
  expect(steps.map((step) => step.text())).toEqual([
    '\u2713Level 1',
    'Targets 2 of 3',
    'Cast'
  ]);
  expect(steps[1]!.classes()).toContain('current');
});

it('CastTray_emits_the_slot_the_pick_and_back', async () => {
  const wrapper = mount(CastTray, {
    props: {
      model: {
        ...MODEL,
        slots: [
          {
            level: 1,
            title: 'Level 1',
            sub: '3 darts, 4 left',
            usable: true,
            selected: false
          },
          {
            level: 2,
            title: 'Level 2',
            sub: 'None left',
            usable: false,
            selected: false
          }
        ]
      }
    }
  });
  await wrapper.findAll('[data-test="tray-slot"]')[0]!.trigger('click');
  await wrapper.get('.remove').trigger('click');
  await wrapper.get('[data-test="tray-back"]').trigger('click');
  expect(wrapper.emitted('pickSlot')).toEqual([[1]]);
  expect(wrapper.emitted('removePick')).toEqual([['wolf_1']]);
  expect(wrapper.emitted('back')).toHaveLength(1);
  expect(
    wrapper.findAll('[data-test="tray-slot"]')[1]!.attributes('disabled')
  ).toBeDefined();
});

it('CastTray_emits_the_picked_condition', async () => {
  const wrapper = mount(CastTray, {
    props: {
      model: {
        ...MODEL,
        conditions: [
          { id: 'blinded', label: 'Blinded', selected: false },
          { id: 'poisoned', label: 'Poisoned', selected: false }
        ]
      }
    }
  });
  await wrapper.findAll('[data-test="tray-condition"]')[1]!.trigger('click');
  expect(wrapper.emitted('pickCondition')).toEqual([['poisoned']]);
});
