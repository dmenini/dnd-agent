import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import ChatInput from '../../../src/components/ChatInput.vue';
import { STRINGS } from '../../../src/strings';

it('ChatInput_enter_emits_send_with_trimmed_text_and_clears', async () => {
  const wrapper = mount(ChatInput, { props: { busy: false } });
  const field = wrapper.find('input');
  await field.setValue('  hold the line  ');
  await field.trigger('keydown', { key: 'Enter' });
  expect(wrapper.emitted('send')).toEqual([['hold the line']]);
  expect(field.element.value).toBe('');
});

it('ChatInput_does_not_send_empty_text', async () => {
  const wrapper = mount(ChatInput, { props: { busy: false } });
  await wrapper.find('input').setValue('   ');
  await wrapper.find('input').trigger('keydown', { key: 'Enter' });
  expect(wrapper.emitted('send')).toBeUndefined();
});

it('ChatInput_the_send_button_sends', async () => {
  const wrapper = mount(ChatInput, { props: { busy: false } });
  await wrapper.find('input').setValue('hi');
  await wrapper.find('button').trigger('click');
  expect(wrapper.emitted('send')).toEqual([['hi']]);
});

it('ChatInput_busy_disables_the_input_and_shows_the_thinking_text', () => {
  const wrapper = mount(ChatInput, { props: { busy: true } });
  const field = wrapper.find('input');
  expect(field.element.disabled).toBe(true);
  expect(field.attributes('placeholder')).toBe(STRINGS.input.thinking);
  expect(wrapper.find('button').element.disabled).toBe(true);
});

it('ChatInput_escape_emits_leave', async () => {
  const wrapper = mount(ChatInput, { props: { busy: false } });
  await wrapper.find('input').trigger('keydown', { key: 'Escape' });
  expect(wrapper.emitted('leave')).toHaveLength(1);
});

it('ChatInput_focus_focuses_the_field', () => {
  const wrapper = mount(ChatInput, {
    props: { busy: false },
    attachTo: document.body
  });
  wrapper.vm.focus();
  expect(document.activeElement).toBe(wrapper.find('input').element);
  wrapper.unmount();
});

it('ChatInput_the_field_has_an_accessible_name', () => {
  const wrapper = mount(ChatInput, { props: { busy: false } });
  const label = wrapper.find('input').attributes('aria-label');
  expect(label).toBeTruthy();
  expect(label).toBe(STRINGS.input.label);
});
