<script setup lang="ts">
import { computed } from 'vue';
import type { Chip } from '../screen/chips';
import { STRINGS } from '../strings';
import KeyCap from './ui/KeyCap.vue';

const props = defineProps<{ chips: Chip[] }>();
const emit = defineEmits<{
  pick: [chip: Chip];
  hover: [chip: Chip | null, anchor: DOMRect | null];
}>();

function show(chip: Chip, event: Event): void {
  emit(
    'hover',
    chip,
    (event.currentTarget as HTMLElement).getBoundingClientRect()
  );
}

function hide(): void {
  emit('hover', null, null);
}

const actions = computed(() =>
  props.chips.filter((chip) => chip.group === 'action')
);
const spells = computed(() =>
  props.chips.filter((chip) => chip.group === 'spell')
);
const others = computed(() =>
  props.chips.filter((chip) => chip.group === 'other')
);
</script>

<template>
  <div class="chips">
    <section v-if="actions.length > 0" class="group">
      <h3 class="heading">{{ STRINGS.chips.actions }}</h3>
      <div class="row">
        <button
          v-for="chip in actions"
          :key="chip.label"
          class="chip"
          type="button"
          data-test="chip"
          @click="$emit('pick', chip)"
          @mouseenter="show(chip, $event)"
          @mouseleave="hide"
          @focus="show(chip, $event)"
          @blur="hide"
        >
          <KeyCap v-if="chip.key !== null">{{ chip.key }}</KeyCap>
          <span class="label">{{ chip.label }}</span>
          <span v-if="chip.mode" class="mode">{{ chip.mode }}</span>
          <em v-if="chip.cost" class="cost">{{ chip.cost }}</em>
        </button>
      </div>
    </section>
    <section v-if="spells.length > 0" class="group">
      <h3 class="heading">{{ STRINGS.chips.spells }}</h3>
      <div class="grid">
        <button
          v-for="chip in spells"
          :key="chip.label"
          class="chip spell"
          type="button"
          data-test="chip"
          @click="$emit('pick', chip)"
          @mouseenter="show(chip, $event)"
          @mouseleave="hide"
          @focus="show(chip, $event)"
          @blur="hide"
        >
          <span class="name"
            ><i class="diamond" aria-hidden="true"></i>{{ chip.label }}</span
          >
          <span class="meta">
            <KeyCap v-if="chip.key !== null">{{ chip.key }}</KeyCap>
            <span class="end">
              <span v-if="chip.tag" class="tag">{{ chip.tag }}</span>
              <em v-if="chip.cost" class="cost">{{ chip.cost }}</em>
            </span>
          </span>
        </button>
      </div>
    </section>
    <section v-if="others.length > 0" class="group">
      <h3 class="heading">{{ STRINGS.chips.other }}</h3>
      <div class="row">
        <button
          v-for="chip in others"
          :key="chip.label"
          class="chip"
          type="button"
          data-test="chip"
          @click="$emit('pick', chip)"
          @mouseenter="show(chip, $event)"
          @mouseleave="hide"
          @focus="show(chip, $event)"
          @blur="hide"
        >
          <KeyCap v-if="chip.key !== null">{{ chip.key }}</KeyCap>
          <span class="label">{{ chip.label }}</span>
          <em v-if="chip.cost" class="cost">{{ chip.cost }}</em>
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chips {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.group {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.heading {
  margin: 0;
  font-family: var(--font-body);
  font-size: 11px;
  font-weight: 400;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--color-muted);
}
.row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 9px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-chip);
  color: var(--color-text);
  font-family: var(--font-body);
  font-size: 14px;
  cursor: pointer;
}
.chip:hover {
  background: var(--surface-chip-hover);
  border-color: rgba(236, 227, 214, 0.38);
}
.chip:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--color-ground),
    0 0 0 4px var(--color-bronze);
}
.spell {
  flex-direction: column;
  align-items: stretch;
  justify-content: center;
  gap: 3px;
  height: 48px;
  text-align: left;
}
.name {
  display: flex;
  align-items: center;
  overflow: hidden;
  white-space: nowrap;
  line-height: 1.2;
}
.diamond {
  flex: none;
  width: 7px;
  height: 7px;
  margin-right: 8px;
  transform: rotate(45deg);
  background: var(--color-mist);
}
.meta {
  display: flex;
  align-items: center;
  line-height: 1;
}
.end {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}
.tag {
  padding: 0 5px;
  border: 1px solid rgba(169, 156, 200, 0.45);
  border-radius: 8px;
  font-size: 11px;
  line-height: 15px;
  color: var(--ink-mist);
}
.cost {
  font-style: normal;
  font-size: 12px;
  color: var(--color-muted);
}
.mode {
  font-size: 12px;
  color: var(--color-bone);
}
</style>
