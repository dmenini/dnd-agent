<script setup lang="ts">
withDefaults(
  defineProps<{
    tone?: 'neutral' | 'danger' | 'good';
    dashed?: boolean;
    struck?: boolean;
  }>(),
  { tone: 'neutral', dashed: false, struck: false }
);
</script>

<template>
  <span class="pill" :class="[`tone-${tone}`, { dashed, struck }]">
    <slot />
  </span>
</template>

<style scoped>
.pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  font-size: 14px;
  color: var(--color-text);
  white-space: nowrap;
}
.tone-danger {
  color: var(--color-danger);
}
.tone-good {
  color: var(--color-good);
}
.dashed {
  border-style: dashed;
  color: var(--color-muted);
}
.struck {
  text-decoration: line-through;
}
</style>
