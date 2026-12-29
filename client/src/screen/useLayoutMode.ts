import { onBeforeUnmount, ref, type Ref } from 'vue';
import { layoutModeFor, type LayoutMode } from './layout';

/** The layout mode for the current window width; it follows the window while the component lives. */
export function useLayoutMode(): Ref<LayoutMode> {
  const mode = ref<LayoutMode>(layoutModeFor(window.innerWidth));
  const update = (): void => {
    mode.value = layoutModeFor(window.innerWidth);
  };
  window.addEventListener('resize', update);
  onBeforeUnmount(() => window.removeEventListener('resize', update));
  return mode;
}
