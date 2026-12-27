<script setup lang="ts">
import type { Tone } from '../../screen/creatures';

withDefaults(
  defineProps<{
    side: 'hero' | 'foe';
    tone: Tone;
    label: string;
    size: 'sm' | 'md' | 'lg';
    state?: 'active' | 'down' | 'ghost';
  }>(),
  { state: undefined }
);
</script>

<template>
  <span
    class="medallion"
    :class="[
      side,
      `tone-${tone}`,
      `size-${size}`,
      state ? `state-${state}` : ''
    ]"
  >
    <span class="label">{{ label }}</span>
  </span>
</template>

<style scoped>
.medallion {
  --ring: var(--color-bronze);
  --diameter: 40px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: var(--diameter);
  height: var(--diameter);
  box-sizing: border-box;
  color: var(--color-head);
  font-family: var(--font-body);
  font-weight: 600;
  font-size: calc(var(--diameter) * 0.42);
}
.size-sm {
  --diameter: 26px;
}
.size-md {
  --diameter: 40px;
}
.size-lg {
  --diameter: 48px;
}
.tone-ember {
  --ring: var(--color-ember);
}
.tone-verd {
  --ring: var(--color-verd);
}
.hero {
  border-radius: 50%;
  border: 3px solid var(--ring);
  background: radial-gradient(
    circle at 35% 30%,
    var(--surface-medallion-from),
    var(--surface-medallion-to) 70%
  );
}
.size-sm.hero {
  border-width: 2px;
}
.foe {
  --ring: var(--color-foe);
  width: calc(var(--diameter) * 0.8);
  height: calc(var(--diameter) * 0.8);
  border-radius: 6px;
  border: 3px solid var(--ring);
  background: radial-gradient(
    circle at 35% 30%,
    var(--surface-foe-from),
    var(--surface-foe-to) 70%
  );
  color: var(--color-foe-ink);
  transform: rotate(45deg);
}
.foe .label {
  transform: rotate(-45deg);
}
.state-active.hero {
  border-width: 4px;
  box-shadow:
    0 0 0 3px var(--color-table),
    0 0 0 5px var(--ring);
}
.state-active.foe {
  box-shadow:
    0 0 0 3px var(--color-table),
    0 0 0 5px var(--color-foe);
}
.state-down {
  background: var(--color-well);
  border-style: dashed;
  color: var(--color-muted);
}
.state-ghost {
  background: transparent;
  border: 2px dashed var(--color-parted-rule);
  color: var(--color-muted);
}
</style>
