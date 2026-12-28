<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import {
  TOOLTIP_WIDTH,
  tooltipTop,
  type TooltipModel
} from '../screen/tooltip';
import { STRINGS } from '../strings';

const props = defineProps<{
  model: TooltipModel | null;
  anchor: DOMRect | null;
}>();

const GAP = 8;
const card = ref<HTMLElement | null>(null);
const height = ref(0);

watch(
  () => [props.model, props.anchor],
  async () => {
    await nextTick();
    height.value = card.value?.offsetHeight ?? 0;
  },
  { flush: 'post' }
);

const style = computed(() => {
  const anchor = props.anchor;
  if (anchor === null) {
    return {};
  }
  const sideLeft =
    document.querySelector('.side')?.getBoundingClientRect().left ??
    anchor.left;
  return {
    width: `${TOOLTIP_WIDTH}px`,
    left: `${Math.max(12, sideLeft - TOOLTIP_WIDTH - GAP)}px`,
    top: `${tooltipTop(anchor.bottom, height.value, window.innerHeight)}px`
  };
});
</script>

<template>
  <aside
    v-if="model !== null && anchor !== null"
    ref="card"
    class="tooltip"
    :style="style"
    data-test="chip-tooltip"
  >
    <div class="top">
      <span class="kind">{{ model.kind }}</span>
      <span class="status">{{ model.status }}</span>
    </div>
    <div class="name">{{ model.name }}</div>
    <div class="subtitle">{{ model.subtitle }}</div>
    <p v-if="model.description" class="description">{{ model.description }}</p>
    <dl class="fields">
      <div v-for="field in model.fields" :key="field.label" class="field">
        <dt>{{ field.label }}</dt>
        <dd>{{ field.value }}</dd>
      </div>
    </dl>
    <div v-if="model.slotsLeft !== null" class="slots" data-test="slots-left">
      <span class="slots-label">{{ STRINGS.tooltip.slotsLeft }}</span>
      <span v-for="slot in model.slotsLeft" :key="slot.level" class="slot">
        <b>{{ slot.level }}</b>
        <i
          v-for="index in slot.left"
          :key="index"
          class="diamond"
          aria-hidden="true"
        ></i>
        <span class="left">{{ slot.left }}</span>
      </span>
    </div>
  </aside>
</template>

<style scoped>
.tooltip {
  position: fixed;
  z-index: 20;
  display: flex;
  flex-direction: column;
  gap: 8px;
  box-sizing: border-box;
  padding: 14px 16px;
  border: 1px solid rgba(169, 156, 200, 0.45);
  border-radius: 10px;
  background: var(--color-raised);
  box-shadow: 0 10px 26px rgba(0, 0, 0, 0.5);
  pointer-events: none;
}
.top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.kind {
  font-family: var(--font-display);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--color-muted);
}
.status {
  padding: 0 8px;
  border-radius: 9px;
  background: var(--color-mist);
  font-size: 12px;
  line-height: 18px;
  color: var(--color-table);
}
.name {
  font-family: var(--font-display);
  font-size: 22px;
  line-height: 1.15;
  color: var(--color-head);
}
.subtitle {
  margin-top: -6px;
  font-size: 13px;
  color: var(--color-muted);
}
.description {
  margin: 0;
  font-size: 14px;
  line-height: 1.5;
  color: var(--color-text);
}
.fields {
  display: flex;
  flex-wrap: wrap;
  row-gap: 10px;
  margin: 2px 0 0;
}
.field {
  width: 50%;
  box-sizing: border-box;
  padding-right: 8px;
}
.field dt {
  font-family: var(--font-display);
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--color-muted);
}
.field dd {
  margin: 1px 0 0;
  font-size: 14px;
  color: var(--color-head);
}
.slots {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 14px;
}
.slots-label {
  width: 100%;
  font-family: var(--font-display);
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--color-muted);
}
.slot {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--color-muted);
}
.slot b {
  margin-right: 2px;
  font-weight: 400;
}
.diamond {
  width: 9px;
  height: 9px;
  transform: rotate(45deg);
  background: var(--color-mist);
}
.left {
  margin-left: 4px;
}
</style>
