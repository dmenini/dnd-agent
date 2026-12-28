<script setup lang="ts">
import { useId } from 'vue';

defineProps<{
  text: string;
  answers: { label: string }[];
  disabled: boolean;
}>();
defineEmits<{ answer: [index: number] }>();
const textId = useId();
</script>

<template>
  <div
    class="question"
    data-test="question"
    role="group"
    :aria-labelledby="textId"
  >
    <p :id="textId" class="text">{{ text }}</p>
    <div class="answers">
      <button
        v-for="(answer, index) in answers"
        :key="index"
        class="answer"
        type="button"
        data-test="answer"
        :disabled="disabled"
        @click="$emit('answer', index)"
      >
        {{ answer.label }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.question {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: var(--color-raised);
}
.text {
  margin: 0;
  font-size: 16px;
  line-height: 1.5;
  color: var(--color-dm-amber);
}
.answers {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.answer {
  padding: 4px 9px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-chip);
  color: var(--color-text);
  font-family: var(--font-body);
  font-size: 14px;
  cursor: pointer;
  overflow-wrap: anywhere;
  text-align: left;
}
.answer:hover:not(:disabled) {
  background: var(--surface-chip-hover);
}
.answer:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--color-ground),
    0 0 0 4px var(--color-bronze);
}
.answer:disabled {
  opacity: 0.45;
  cursor: default;
}
</style>
