import { mount } from '@vue/test-utils';
import { beforeEach, expect, it } from 'vitest';
import { sfx } from '../../../src/audio/sfx';
import SoundToggle from '../../../src/components/SoundToggle.vue';
import { STRINGS } from '../../../src/strings';

beforeEach(() => {
  sfx.setMuted(false);
});

it('SoundToggle_is_an_icon_button_with_an_accessible_label', async () => {
  const wrapper = mount(SoundToggle);
  const button = wrapper.get('[data-test="sound-toggle"]');
  expect(button.text()).toBe('');
  expect(button.find('svg').exists()).toBe(true);
  expect(button.attributes('aria-label')).toBe(STRINGS.sound.on);
  expect(button.attributes('title')).toBe(STRINGS.sound.on);
});

it('SoundToggle_click_mutes_and_switches_the_icon_and_label', async () => {
  const wrapper = mount(SoundToggle);
  const button = wrapper.get('[data-test="sound-toggle"]');
  const iconOn = button.html();
  await button.trigger('click');
  expect(sfx.muted).toBe(true);
  expect(button.attributes('aria-label')).toBe(STRINGS.sound.off);
  expect(button.html()).not.toBe(iconOn);
  await button.trigger('click');
  expect(sfx.muted).toBe(false);
  expect(button.attributes('aria-label')).toBe(STRINGS.sound.on);
});

it('SoundToggle_credits_link_opens_the_credits_file_in_a_new_tab', () => {
  const link = mount(SoundToggle).get('[data-test="sound-credits"]');
  expect(link.attributes()).toMatchObject({
    href: '/sfx/CREDITS.md',
    target: '_blank',
    rel: 'noopener'
  });
  expect(link.text()).toBe(STRINGS.sound.credits);
});
