<script setup lang="ts">
import { ref, watch } from 'vue';
import { STRINGS } from '../strings';
import ActionButton from './ui/ActionButton.vue';
import KeyCap from './ui/KeyCap.vue';

const props = defineProps<{
  busy: boolean;
  /** The last line the server accepted; the field keeps its text until then. */
  accepted: { text: string; seq: number } | null;
}>();
const emit = defineEmits<{ send: [text: string]; leave: [] }>();

const text = ref('');
const field = ref<HTMLInputElement | null>(null);

function send(): void {
  if (props.busy) {
    return;
  }
  const trimmed = text.value.trim();
  if (trimmed === '') {
    return;
  }
  emit('send', trimmed);
}

watch(
  () => props.accepted,
  (accepted) => {
    if (accepted && text.value.trim() === accepted.text) {
      text.value = '';
    }
  }
);

function focus(): void {
  field.value?.focus();
}

defineExpose({ focus });
</script>

<template>
  <div class="input" :class="{ busy }">
    <input
      ref="field"
      v-model="text"
      class="field"
      type="text"
      data-test="chat-field"
      :aria-label="STRINGS.input.label"
      :readonly="busy"
      :aria-busy="busy"
      :placeholder="busy ? STRINGS.input.thinking : STRINGS.input.placeholder"
      @keydown.enter.prevent="send"
      @keydown.esc.prevent="emit('leave')"
    />
    <ActionButton :disabled="busy" @click="send">
      {{ STRINGS.buttons.send }}
      <template #key-hint
        ><KeyCap>{{ STRINGS.keys.enter }}</KeyCap></template
      >
    </ActionButton>
  </div>
</template>

<style scoped>
.input {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: var(--size-input);
  box-sizing: border-box;
  padding: 0 8px 0 16px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface-input);
}
.input:focus-within {
  border-color: var(--color-bronze);
}
.input.busy {
  opacity: 0.6;
}
.field {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--color-text);
  font-family: var(--font-body);
  font-size: 16px;
}
.field::placeholder {
  color: var(--color-muted);
}
</style>
