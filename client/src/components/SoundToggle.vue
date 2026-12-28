<script setup lang="ts">
import { ref } from 'vue';
import { sfx } from '../audio/sfx';
import { STRINGS } from '../strings';

const muted = ref(sfx.muted);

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
      data-test="sound-toggle"
      @click="toggle"
    >
      {{ muted ? STRINGS.sound.off : STRINGS.sound.on }}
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
  padding: 2px 10px;
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  background: none;
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}
.credits {
  color: var(--color-muted);
}
</style>
