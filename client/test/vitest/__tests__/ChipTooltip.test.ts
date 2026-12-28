import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import ChipTooltip from '../../../src/components/ChipTooltip.vue';
import type { TooltipModel } from '../../../src/screen/tooltip';

const MODEL: TooltipModel = {
  kind: 'Spell',
  name: 'Shatter',
  subtitle: '2nd-level evocation',
  description: 'A sudden loud ringing noise.',
  fields: [{ label: 'Damage', value: '3d8 thunder' }],
  slotsLeft: [{ level: 1, left: 2 }],
  status: 'Preview'
};

function rect(bottom: number): DOMRect {
  return { bottom, top: bottom - 30, left: 900, right: 1000 } as DOMRect;
}

it('ChipTooltip_clamps_inside_the_window', () => {
  window.innerHeight = 800;
  const low = mount(ChipTooltip, {
    props: { model: MODEL, anchor: rect(2000) }
  });
  expect(low.get('[data-test="chip-tooltip"]').attributes('style')).toContain(
    'top: 788px'
  );
  const high = mount(ChipTooltip, {
    props: { model: MODEL, anchor: rect(10) }
  });
  expect(high.get('[data-test="chip-tooltip"]').attributes('style')).toContain(
    'top: 64px'
  );
});

it('ChipTooltip_shows_the_card_and_nothing_without_a_model', () => {
  const shown = mount(ChipTooltip, {
    props: { model: MODEL, anchor: rect(400) }
  });
  expect(shown.text()).toContain('Shatter');
  expect(shown.text()).toContain('Preview');
  expect(shown.text()).toContain('3d8 thunder');
  expect(shown.get('[data-test="chip-tooltip"]').attributes('style')).toContain(
    'width: 260px'
  );
  const hidden = mount(ChipTooltip, { props: { model: null, anchor: null } });
  expect(hidden.find('[data-test="chip-tooltip"]').exists()).toBe(false);
});
