<script setup lang="ts">
import { onMounted, ref } from 'vue';
import type { Choice } from '../protocol/protocol';
import type { Chip } from '../screen/chips';
import KeyCap from './ui/KeyCap.vue';

defineProps<{ foeName: string; chips: Chip[] }>();
const emit = defineEmits<{ pick: [choice: Choice]; close: [] }>();

const root = ref<HTMLElement | null>(null);

function entries(): HTMLButtonElement[] {
  return Array.from(root.value?.querySelectorAll('button') ?? []);
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.stopPropagation();
    emit('close');
    return;
  }
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') {
    return;
  }
  event.preventDefault();
  const buttons = entries();
  const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
  const step = event.key === 'ArrowDown' ? 1 : -1;
  const next = Math.min(buttons.length - 1, Math.max(0, current + step));
  buttons[next]?.focus();
}

onMounted(() => entries()[0]?.focus());
</script>

<template>
  <div
    ref="root"
    class="popover"
    role="dialog"
    :aria-label="foeName"
    data-test="foe-popover"
    @keydown="onKeydown"
  >
    <div class="title">{{ foeName }}</div>
    <button
      v-for="(chip, index) in chips"
      :key="index"
      class="entry"
      type="button"
      data-test="popover-entry"
      @click="chip.choice && emit('pick', chip.choice)"
    >
      <KeyCap v-if="chip.key !== null">{{ chip.key }}</KeyCap>
      <span class="label">{{ chip.label }}</span>
      <span v-if="chip.mode" class="mode">{{ chip.mode }}</span>
      <em class="cost">{{ chip.cost }}</em>
    </button>
  </div>
</template>

<style scoped>
.popover {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 280px;
  padding: 8px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--color-ground);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.45);
}
.title {
  padding: 0 2px 4px;
  font-family: var(--font-display);
  font-size: 14px;
  color: var(--color-muted);
}
.entry {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-chip);
  color: var(--color-text);
  font-family: var(--font-body);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}
.entry:hover {
  background: var(--surface-chip-hover);
}
.entry:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--color-ground),
    0 0 0 4px var(--color-bronze);
}
.cost {
  margin-left: auto;
  font-style: normal;
  font-size: 12px;
  color: var(--color-muted);
}
.mode {
  font-size: 12px;
  color: var(--color-bone);
}
</style>
