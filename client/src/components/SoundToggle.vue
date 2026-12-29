<script setup lang="ts">
import { computed, ref } from 'vue';
import { sfx } from '../audio/sfx';
import { STRINGS } from '../strings';

const muted = ref(sfx.muted);
const label = computed(() =>
  muted.value ? STRINGS.sound.off : STRINGS.sound.on
);

function toggle(): void {
  sfx.setMuted(!muted.value);
  muted.value = sfx.muted;
}
</script>

<template>
  <span class="sound">
    <button
      type="button"
      class="toggle"
      :aria-pressed="!muted"
      :aria-label="label"
      :title="label"
      data-test="sound-toggle"
      @click="toggle"
    >
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
        <path d="M4 9v6h4l5 4V5L8 9H4z" fill="currentColor" stroke="none" />
        <path
          v-if="muted"
          d="M16 9l5 6M21 9l-5 6"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
        <path
          v-else
          d="M16 9a4 4 0 010 6M18.5 6.5a8 8 0 010 11"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
    </button>
    <a
      class="credits"
      href="/sfx/CREDITS.md"
      target="_blank"
      rel="noopener"
      data-test="sound-credits"
      >{{ STRINGS.sound.credits }}</a
    >
  </span>
</template>

<style scoped>
.sound {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  font-size: 14px;
}
.toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px 8px;
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  background: none;
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}
.credits {
  color: var(--color-muted);
  white-space: nowrap;
}
</style>
