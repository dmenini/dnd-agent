import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import StatusBar from '../../../src/components/StatusBar.vue';

it.each([
  ['connecting', 'Connecting to the table…'],
  ['closed', 'Reconnecting to the table…']
] as const)('StatusBar_words_the_%s_status', (status, text) => {
  const wrapper = mount(StatusBar, { props: { status, error: null } });
  expect(wrapper.find('[data-test="connection"]').text()).toBe(text);
});

it('StatusBar_shows_nothing_while_the_socket_is_open', () => {
  const wrapper = mount(StatusBar, { props: { status: 'open', error: null } });
  expect(wrapper.find('[data-test="connection"]').exists()).toBe(false);
});
