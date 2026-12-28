<script setup lang="ts">
import { STRINGS } from '../strings';
import { nextTick, onMounted, ref, watch } from 'vue';
import type { ChronicleItem } from '../screen/chronicle';
import QuestionCard from './ui/QuestionCard.vue';

const props = defineProps<{
  items: ChronicleItem[];
  openPromptId: number | null;
}>();
const emit = defineEmits<{
  answer: [item: Extract<ChronicleItem, { kind: 'question' }>, index: number];
}>();
const scroller = ref<HTMLElement | null>(null);

function scrollToNewest(): void {
  const element = scroller.value;
  if (element) {
    element.scrollTop = element.scrollHeight;
  }
}

onMounted(scrollToNewest);
watch(
  () => props.items.length,
  () => nextTick(scrollToNewest)
);
</script>

<template>
  <div ref="scroller" class="chronicle" data-test="chronicle">
    <div class="thread">
      <template v-for="(item, index) in items" :key="index">
        <div v-if="item.kind === 'round'" class="round" data-test="round">
          <span>{{ STRINGS.round(item.round) }}</span>
        </div>
        <p
          v-else-if="item.kind === 'narration'"
          class="narration"
          data-test="narration"
        >
          {{ item.text }}
        </p>
        <p
          v-else-if="item.kind === 'say'"
          class="say"
          :class="{ ignored: item.ignored }"
          data-test="say"
        >
          {{ item.text }}
          <span v-if="item.ignored" class="note" data-test="say-ignored">{{
            STRINGS.chat.ignored
          }}</span>
        </p>
        <QuestionCard
          v-else-if="item.kind === 'question'"
          :text="item.question.text"
          :answers="item.question.answers"
          :disabled="item.promptId !== openPromptId"
          @answer="(index) => emit('answer', item, index)"
        />
        <p v-else class="line" data-test="line">{{ item.text }}</p>
      </template>
    </div>
  </div>
</template>

<style scoped>
.chronicle {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}
.thread {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px 24px 12px;
}
.round {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--color-muted);
}
.round::before,
.round::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--line);
}
.narration {
  margin: 0;
  font-size: 16px;
  line-height: 1.55;
  color: var(--ink-narration);
}
.say {
  margin: 0;
  font-size: 16px;
  font-style: italic;
  color: var(--color-head);
}
.say.ignored {
  color: var(--color-muted);
}
.say .note {
  margin-left: 8px;
  font-size: 13px;
  font-style: normal;
}
.line {
  margin: 0;
  font-size: 14px;
  color: var(--color-muted);
}
</style>
