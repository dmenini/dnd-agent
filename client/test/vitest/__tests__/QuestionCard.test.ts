import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import QuestionCard from '../../../src/components/ui/QuestionCard.vue';

const ANSWERS = [{ label: 'Goblin' }, { label: 'Wolf' }];

it('QuestionCard_shows_the_text_and_one_button_per_answer', () => {
  const wrapper = mount(QuestionCard, {
    props: { text: 'Which one?', answers: ANSWERS, disabled: false }
  });
  expect(wrapper.text()).toContain('Which one?');
  expect(wrapper.findAll('[data-test="answer"]')).toHaveLength(2);
});

it('QuestionCard_emits_answer_with_the_index_on_click', async () => {
  const wrapper = mount(QuestionCard, {
    props: { text: 'Which one?', answers: ANSWERS, disabled: false }
  });
  await wrapper.findAll('[data-test="answer"]')[1]!.trigger('click');
  expect(wrapper.emitted('answer')).toEqual([[1]]);
});

it('QuestionCard_blocks_answers_while_disabled', async () => {
  const wrapper = mount(QuestionCard, {
    props: { text: 'Which one?', answers: ANSWERS, disabled: true }
  });
  await wrapper.findAll('[data-test="answer"]')[0]!.trigger('click');
  expect(wrapper.emitted('answer')).toBeUndefined();
});

it('QuestionCard_is_a_group_named_by_its_question_text', () => {
  const first = mount(QuestionCard, {
    props: { text: 'First?', answers: ANSWERS, disabled: false }
  });
  const second = mount(QuestionCard, {
    props: { text: 'Second?', answers: ANSWERS, disabled: false }
  });
  const root = first.find('[role="group"]');
  const labelId = root.attributes('aria-labelledby')!;
  expect(first.find(`#${labelId}`).text()).toBe('First?');
  expect(second.find('[role="group"]').attributes('aria-labelledby')).not.toBe(
    labelId
  );
});
