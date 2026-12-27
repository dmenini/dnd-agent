<script setup lang="ts">
withDefaults(defineProps<{ disabled?: boolean }>(), { disabled: false });
</script>

<template>
  <button class="action-button" :disabled="disabled" type="button">
    <slot />
    <slot name="key-hint" />
  </button>
</template>

<style scoped>
.action-button {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 8px 16px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: var(--color-action);
  color: var(--color-action-ink);
  font-family: var(--font-body);
  font-size: 14px;
  cursor: pointer;
}
.action-button:hover:not(:disabled) {
  background: var(--color-primary-hover);
}
.action-button:active:not(:disabled) {
  background: var(--color-primary-pressed);
  transform: translateY(1px);
}
.action-button:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--color-ground),
    0 0 0 4px var(--color-bronze);
}
.action-button:disabled {
  opacity: 0.45;
  cursor: default;
}
</style>
