<script setup lang="ts">
import type { Tone } from '../../screen/creatures';

defineProps<{ percent: number; tone: Tone }>();
</script>

<template>
  <div class="track" role="progressbar" :aria-valuenow="Math.round(percent)">
    <div
      class="fill"
      :class="`tone-${tone}`"
      :style="{ width: `${percent}%` }"
    ></div>
  </div>
</template>

<style scoped>
.track {
  height: 8px;
  border-radius: 4px;
  background: var(--color-well);
  overflow: hidden;
}
.fill {
  height: 100%;
  background: var(--color-bronze);
}
.tone-ember {
  background: var(--color-ember-fill);
}
.tone-mist {
  background: var(--color-mist-fill);
}
.tone-verd {
  background: var(--color-verd-fill);
}
</style>
