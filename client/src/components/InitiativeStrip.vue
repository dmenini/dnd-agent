<script setup lang="ts">
import { STRINGS } from '../strings';
import type { InitiativeEntry } from '../screen/initiative';
import TokenMedallion from './ui/TokenMedallion.vue';

defineProps<{ entries: InitiativeEntry[]; round: number }>();
</script>

<template>
  <div class="strip">
    <span class="round">{{ STRINGS.round(round) }}</span>
    <span
      v-for="entry in entries"
      :key="entry.id"
      class="entry"
      :class="{ current: entry.current, down: entry.down }"
      data-test="initiative-entry"
    >
      <TokenMedallion
        :side="entry.side"
        :tone="entry.tone"
        :label="entry.label"
        size="sm"
        :down="entry.down"
      />
      <b>{{ entry.name }}</b>
    </span>
  </div>
</template>

<style scoped>
.strip {
  display: flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.round {
  margin-right: 8px;
  font-size: 12px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--color-muted);
}
.entry {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px 4px 4px;
  border-radius: 18px;
  font-size: 14px;
}
.entry b {
  font-weight: 600;
}
.entry.current {
  background: rgba(236, 227, 214, 0.08);
}
.entry.down {
  color: var(--color-muted);
}
</style>
