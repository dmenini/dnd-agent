import { mount } from '@vue/test-utils';
import { afterEach, expect, it } from 'vitest';
import { defineComponent } from 'vue';
import { layoutModeFor } from '../../../src/screen/layout';
import { useLayoutMode } from '../../../src/screen/useLayoutMode';
import { BREAKPOINTS, parseTokenLengths } from '../../../src/map/theme';

const ORIGINAL_WIDTH = window.innerWidth;

afterEach(() => {
  window.innerWidth = ORIGINAL_WIDTH;
});

it('parseTokenLengths_reads_the_breakpoints_in_pixels', () => {
  const css =
    ':root { --breakpoint-wide: 1200px; --breakpoint-tiny: 400px; --size-header: 56px; }';
  expect(parseTokenLengths(css)).toEqual({ wide: 1200, tiny: 400 });
});

it('BREAKPOINTS_come_from_the_design_tokens', () => {
  expect(BREAKPOINTS.compact).toBeGreaterThan(BREAKPOINTS.stacked!);
  expect(BREAKPOINTS.stacked).toBeGreaterThan(0);
});

it.each([
  [BREAKPOINTS.compact! + 1, 'wide'],
  [BREAKPOINTS.compact, 'compact'],
  [BREAKPOINTS.stacked! + 1, 'compact'],
  [BREAKPOINTS.stacked, 'stacked'],
  [1, 'stacked']
])('layoutModeFor_%s_is_%s', (width, expected) => {
  expect(layoutModeFor(width as number)).toBe(expected);
});

it('useLayoutMode_follows_the_window_width', async () => {
  window.innerWidth = BREAKPOINTS.compact! + 1;
  let mode!: ReturnType<typeof useLayoutMode>;
  const wrapper = mount(
    defineComponent({
      setup() {
        mode = useLayoutMode();
        return () => null;
      }
    })
  );
  expect(mode.value).toBe('wide');
  window.innerWidth = BREAKPOINTS.stacked!;
  window.dispatchEvent(new Event('resize'));
  expect(mode.value).toBe('stacked');
  wrapper.unmount();
  window.innerWidth = BREAKPOINTS.compact! + 1;
  window.dispatchEvent(new Event('resize'));
  expect(mode.value).toBe('stacked'); // the listener is gone after unmount
});
