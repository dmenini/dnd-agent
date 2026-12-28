import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import TurnBanner from '../../../src/components/TurnBanner.vue';
import type { BannerModel } from '../../../src/screen/banner';

function model(overrides: Partial<BannerModel> = {}): BannerModel {
  return {
    tone: 'ember',
    initial: 'A',
    title: 'Aria, your turn',
    numberedTitle: false,
    subtitle: 'Round 3',
    economy: [
      { label: 'Action', spent: true },
      { label: 'Reaction', spent: false }
    ],
    showDots: false,
    canEndTurn: true,
    canStartNewFight: false,
    reveal: false,
    ...overrides
  };
}

it('TurnBanner_emits_end_turn_when_the_button_is_clicked', async () => {
  const wrapper = mount(TurnBanner, { props: { model: model() } });
  await wrapper.find('[data-test="end-turn"]').trigger('click');
  expect(wrapper.emitted('endTurn')).toHaveLength(1);
});

it('TurnBanner_hides_the_end_turn_button_when_it_cannot_end', () => {
  const wrapper = mount(TurnBanner, {
    props: { model: model({ canEndTurn: false }) }
  });
  expect(wrapper.find('[data-test="end-turn"]').exists()).toBe(false);
});

it('TurnBanner_uses_the_numbered_face_class_for_digit_titles', () => {
  const wrapper = mount(TurnBanner, {
    props: {
      model: model({
        title: 'Wolf 1 is acting',
        numberedTitle: true,
        tone: 'foe'
      })
    }
  });
  expect(wrapper.find('[data-test="title"]').classes()).toContain('numbered');
});

it('TurnBanner_marks_spent_economy_pills', () => {
  const wrapper = mount(TurnBanner, { props: { model: model() } });
  const pills = wrapper.findAll('[data-test="economy"]');
  expect(pills.map((pill) => pill.classes().includes('spent'))).toEqual([
    true,
    false
  ]);
});

it('TurnBanner_emits_new_fight_when_the_button_is_clicked', async () => {
  const wrapper = mount(TurnBanner, {
    props: { model: model({ canEndTurn: false, canStartNewFight: true }) }
  });
  await wrapper.find('[data-test="new-fight"]').trigger('click');
  expect(wrapper.emitted('newFight')).toHaveLength(1);
});

it('TurnBanner_hides_the_new_fight_button_during_play', () => {
  const wrapper = mount(TurnBanner, { props: { model: model() } });
  expect(wrapper.find('[data-test="new-fight"]').exists()).toBe(false);
});

it('TurnBanner_plays_the_reveal_only_for_an_outcome_banner', () => {
  const plain = mount(TurnBanner, { props: { model: model() } });
  expect(plain.classes()).not.toContain('reveal');
  const outcome = mount(TurnBanner, {
    props: { model: model({ reveal: true }) }
  });
  expect(outcome.classes()).toContain('reveal');
});
