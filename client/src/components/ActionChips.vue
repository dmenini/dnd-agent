<script setup lang="ts">
import type { Choice } from '../protocol/protocol';
import type { Chip } from '../screen/chips';
import KeyCap from './ui/KeyCap.vue';

defineProps<{ chips: Chip[] }>();
defineEmits<{ pick: [choice: Choice] }>();
</script>

<template>
  <div class="chips">
    <button
      v-for="(chip, index) in chips"
      :key="index"
      class="chip"
      type="button"
      data-test="chip"
      @click="$emit('pick', chip.choice)"
    >
      <KeyCap v-if="chip.key !== null">{{ chip.key }}</KeyCap>
      <span class="label">{{ chip.label }}</span>
      <span v-if="chip.mode" class="mode">{{ chip.mode }}</span>
      <em class="cost">{{ chip.cost }}</em>
    </button>
  </div>
</template>

<style scoped>
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 9px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-chip);
  color: var(--color-text);
  font-family: var(--font-body);
  font-size: 14px;
  cursor: pointer;
}
.chip:hover {
  background: var(--surface-chip-hover);
  border-color: rgba(236, 227, 214, 0.38);
}
.chip:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--color-ground),
    0 0 0 4px var(--color-bronze);
}
.cost {
  font-style: normal;
  font-size: 12px;
  color: var(--color-muted);
}
.mode {
  font-size: 12px;
  color: var(--color-bone);
}
</style>
