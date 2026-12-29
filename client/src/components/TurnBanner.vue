<script setup lang="ts">
import { STRINGS } from '../strings';
import type { BannerModel } from '../screen/banner';
import ActionButton from './ui/ActionButton.vue';
import KeyCap from './ui/KeyCap.vue';
import TokenMedallion from './ui/TokenMedallion.vue';
import InfoPill from './ui/InfoPill.vue';

defineProps<{ model: BannerModel }>();
defineEmits<{ endTurn: []; newFight: [] }>();
</script>

<template>
  <section
    class="banner"
    :class="[`wash-${model.tone}`, { reveal: model.reveal }]"
  >
    <TokenMedallion
      v-if="model.initial !== null"
      :side="model.tone === 'foe' ? 'foe' : 'hero'"
      :tone="
        model.tone === 'foe' || model.tone === 'plain' ? 'bronze' : model.tone
      "
      :label="model.initial"
      size="md"
    />
    <div class="words">
      <h2
        class="title"
        :class="{ numbered: model.numberedTitle }"
        data-test="title"
      >
        {{ model.title }}
        <span v-if="model.showDots" class="dots"><i></i><i></i><i></i></span>
      </h2>
      <p class="subtitle">{{ model.subtitle }}</p>
    </div>
    <div class="economy">
      <InfoPill
        v-for="pill in model.economy"
        :key="pill.label"
        :dashed="pill.spent"
        :struck="pill.spent"
        :class="{ spent: pill.spent, casting: pill.casting }"
        data-test="economy"
      >
        {{ pill.label }}
      </InfoPill>
    </div>
    <ActionButton
      v-if="model.canStartNewFight"
      data-test="new-fight"
      @click="$emit('newFight')"
    >
      {{ STRINGS.buttons.newFight }}
    </ActionButton>
    <ActionButton
      v-if="model.canEndTurn"
      data-test="end-turn"
      @click="$emit('endTurn')"
    >
      {{ STRINGS.buttons.endTurn }}
      <template #key-hint
        ><KeyCap>{{ STRINGS.keys.endTurn }}</KeyCap></template
      >
    </ActionButton>
  </section>
</template>

<style scoped>
.banner {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-sm) var(--space-md);
  min-height: var(--size-banner);
  box-sizing: border-box;
  padding: 10px 16px;
  border-radius: 10px;
  background: var(--wash-plain);
}
.wash-ember {
  background: var(--wash-ember);
}
.casting {
  border-color: var(--color-mist);
  background: var(--surface-banner-cast);
  color: var(--color-head);
}
.wash-mist {
  background: var(--wash-mist);
}
.wash-verd {
  background: var(--wash-verd);
}
.wash-foe {
  background: var(--wash-foe);
}
.words {
  flex: 1 1 var(--size-banner-words-min);
  min-width: 0;
}
.title {
  margin: 0;
  font-family: var(--font-display);
  font-weight: 400;
  font-size: 28px;
  line-height: 1.1;
  color: var(--color-head);
}
.title.numbered {
  font-family: var(--font-body);
  font-weight: 600;
  font-size: 26px;
}
.subtitle {
  margin: 2px 0 0;
  font-size: 14px;
  color: var(--color-muted);
}
.economy {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.dots i {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-left: 4px;
  border-radius: 50%;
  background: var(--color-muted);
  animation: fade 1.2s infinite;
}
.dots i:nth-child(2) {
  animation-delay: 0.2s;
}
.dots i:nth-child(3) {
  animation-delay: 0.4s;
}
.reveal {
  animation: reveal 700ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
}
.reveal .title {
  animation: reveal-title 900ms ease-out both;
}
@keyframes reveal {
  from {
    opacity: 0;
    transform: scale(0.96) translateY(-8px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@keyframes reveal-title {
  from {
    letter-spacing: 0.25em;
    opacity: 0;
  }
  to {
    letter-spacing: normal;
    opacity: 1;
  }
}
@media (prefers-reduced-motion: reduce) {
  .reveal,
  .reveal .title {
    animation: none;
  }
}
@keyframes fade {
  0%,
  100% {
    opacity: 0.2;
  }
  50% {
    opacity: 1;
  }
}
</style>
