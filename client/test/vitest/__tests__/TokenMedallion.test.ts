import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import TokenMedallion from '../../../src/components/ui/TokenMedallion.vue';

it('Medallion_renders_a_disc_for_heroes_and_a_diamond_for_foes', () => {
  const hero = mount(TokenMedallion, {
    props: { side: 'hero', tone: 'ember', label: 'A', size: 'md' }
  });
  const foe = mount(TokenMedallion, {
    props: { side: 'foe', tone: 'bronze', label: '1', size: 'md' }
  });
  expect(hero.classes()).toEqual(
    expect.arrayContaining(['hero', 'tone-ember'])
  );
  expect(foe.classes()).toContain('foe');
  expect(hero.text()).toBe('A');
  expect(foe.text()).toBe('1');
});
