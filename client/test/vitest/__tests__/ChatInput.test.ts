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

it('ChatInput_busy_makes_the_input_read_only_and_shows_the_thinking_text', () => {
  const wrapper = mount(ChatInput, { props: { busy: true } });
  const field = wrapper.find('input');
  expect(field.element.readOnly).toBe(true);
  expect(field.element.disabled).toBe(false);
  expect(field.attributes('aria-busy')).toBe('true');
  expect(field.attributes('placeholder')).toBe(STRINGS.input.thinking);
  expect(wrapper.find('button').element.disabled).toBe(true);
});

it('ChatInput_busy_keeps_the_focus_in_the_field', async () => {
  const wrapper = mount(ChatInput, {
    props: { busy: false },
    attachTo: document.body
  });
  const field = wrapper.find('input');
  field.element.focus();
  await wrapper.setProps({ busy: true });
  expect(document.activeElement).toBe(field.element);
  wrapper.unmount();
});

it('ChatInput_enter_does_not_send_while_busy', async () => {
  const wrapper = mount(ChatInput, { props: { busy: true } });
  await wrapper.find('input').setValue('hi');
  await wrapper.find('input').trigger('keydown', { key: 'Enter' });
  expect(wrapper.emitted('send')).toBeUndefined();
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
