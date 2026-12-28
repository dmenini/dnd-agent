import { mount } from '@vue/test-utils';
import { beforeEach, expect, it } from 'vitest';
import { sfx } from '../../../src/audio/sfx';
import SoundToggle from '../../../src/components/SoundToggle.vue';
import { STRINGS } from '../../../src/strings';

beforeEach(() => {
  sfx.setMuted(false);
});

it('SoundToggle_click_mutes_and_shows_the_off_label', async () => {
  const wrapper = mount(SoundToggle);
  const button = wrapper.get('[data-test="sound-toggle"]');
  expect(button.text()).toBe(STRINGS.sound.on);
  await button.trigger('click');
  expect(sfx.muted).toBe(true);
  expect(button.text()).toBe(STRINGS.sound.off);
  await button.trigger('click');
  expect(sfx.muted).toBe(false);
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
