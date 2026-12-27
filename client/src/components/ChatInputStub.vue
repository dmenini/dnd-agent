<script setup lang="ts">
import ActionButton from './ui/ActionButton.vue';
import KeyCap from './ui/KeyCap.vue';
</script>

<template>
  <div class="input" aria-disabled="true">
    <span class="placeholder">Typing comes later. Use the buttons.</span>
    <ActionButton disabled>
      Send
      <template #key-hint><KeyCap>Enter</KeyCap></template>
    </ActionButton>
  </div>
</template>

<style scoped>
.input {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: var(--size-input);
  box-sizing: border-box;
  padding: 0 8px 0 16px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface-input);
  opacity: 0.6;
}
.placeholder {
  font-size: 16px;
  color: var(--color-muted);
}
</style>
