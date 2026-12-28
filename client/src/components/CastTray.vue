<script setup lang="ts">
import type { TrayModel } from '../screen/tray';
import { STRINGS } from '../strings';
import ActionButton from './ui/ActionButton.vue';
import KeyCap from './ui/KeyCap.vue';

defineProps<{ model: TrayModel }>();
defineEmits<{
  pickSlot: [level: number];
  pickCondition: [id: string];
  removePick: [id: string];
  confirm: [];
  back: [];
}>();
</script>

<template>
  <section class="tray" data-test="cast-tray" :aria-label="model.title">
    <header class="head">
      <i class="mark" aria-hidden="true"></i>
      <div class="name">
        <b class="title">{{ model.title }}</b>
        <div v-if="model.facts.length > 0" class="facts">
          <span v-for="fact in model.facts" :key="fact" class="fact">{{
            fact
          }}</span>
        </div>
      </div>
      <button
        class="back"
        type="button"
        data-test="tray-back"
        @click="$emit('back')"
      >
        <KeyCap>{{ STRINGS.keys.escape }}</KeyCap
        >{{ model.backLabel }}
      </button>
    </header>
    <ol class="steps">
      <li
        v-for="step in model.steps"
        :key="step.name"
        class="step"
        :class="step.status"
        data-test="tray-step"
      >
        <i v-if="step.status === 'done'" class="check" aria-hidden="true"
          >&#10003;</i
        >{{ step.name }}
      </li>
    </ol>
    <template v-if="model.slots !== null">
      <p class="question">{{ STRINGS.tray.whichSlot }}</p>
      <div class="slots">
        <button
          v-for="slot in model.slots"
          :key="slot.level"
          class="slot"
          :class="{ selected: slot.selected }"
          type="button"
          :disabled="!slot.usable"
          data-test="tray-slot"
          @click="$emit('pickSlot', slot.level)"
        >
          <b>{{ slot.title }}</b>
          <span>{{ slot.sub }}</span>
        </button>
      </div>
    </template>
    <div v-if="model.picks.length > 0" class="picks">
      <span
        v-for="(pick, index) in model.picks"
        :key="index"
        class="pick"
        data-test="tray-pick"
      >
        <i class="count">{{ index + 1 }}</i>
        <span class="label">{{ pick.label }}</span>
        <button
          class="remove"
          type="button"
          :aria-label="STRINGS.tray.removePick(pick.label)"
          @click="$emit('removePick', pick.id)"
        >
          &times;
        </button>
      </span>
    </div>
    <template v-if="model.conditions !== null">
      <p class="question">{{ STRINGS.tray.whichCondition }}</p>
      <div class="conditions">
        <button
          v-for="condition in model.conditions"
          :key="condition.id"
          class="slot"
          :class="{ selected: condition.selected }"
          type="button"
          data-test="tray-condition"
          @click="$emit('pickCondition', condition.id)"
        >
          <b>{{ condition.label }}</b>
        </button>
      </div>
    </template>
    <span v-if="model.sculpt" class="sculpt" data-test="tray-sculpt">{{
      STRINGS.tray.sculpt(model.sculpt.used, model.sculpt.max)
    }}</span>
    <ActionButton
      class="confirm"
      :disabled="!model.confirm.enabled"
      data-test="tray-confirm"
      @click="$emit('confirm')"
    >
      <span class="key"
        ><KeyCap>{{ STRINGS.keys.enter }}</KeyCap></span
      >
      {{ model.confirm.label }}
    </ActionButton>
  </section>
</template>

<style scoped>
.tray {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px 14px;
  border: 1px solid rgba(169, 156, 200, 0.4);
  border-radius: 10px;
  background: var(--surface-tray);
}
.head {
  display: flex;
  align-items: center;
  gap: 12px;
}
.mark {
  flex: none;
  width: 10px;
  height: 10px;
  margin: 0 2px;
  transform: rotate(45deg);
  background: var(--color-mist);
}
.name {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.title {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 400;
  line-height: 1.15;
  color: var(--color-head);
}
.facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}
.fact {
  padding: 0 6px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  font-size: 11px;
  line-height: 16px;
  color: var(--color-muted);
  white-space: nowrap;
}
.back {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-chip);
  color: var(--color-text);
  font-family: var(--font-body);
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
}
.back:hover {
  background: var(--surface-chip-hover);
}
.steps {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 12px;
}
.step {
  color: var(--color-muted);
  white-space: nowrap;
}
.step.current {
  font-weight: 600;
  color: var(--color-head);
}
.step.done {
  color: var(--ink-mist);
}
.check {
  margin-right: 4px;
  font-style: normal;
}
.question {
  margin: 0;
  font-size: 14px;
  color: var(--color-text);
}
.slots {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.slot {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 1px;
  padding: 7px 12px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-chip);
  color: var(--color-text);
  font-family: var(--font-body);
  text-align: left;
  cursor: pointer;
}
.slot b {
  font-size: 15px;
  font-weight: 400;
}
.slot span {
  font-size: 12px;
  color: var(--color-muted);
}
.slot:hover:not(:disabled) {
  background: var(--surface-chip-hover);
}
.slot.selected {
  border-color: var(--color-mist);
}
.slot:disabled {
  opacity: 0.45;
  cursor: default;
}
.conditions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.picks {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.pick {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 3px 4px;
  border: 1px solid rgba(241, 232, 218, 0.45);
  border-radius: 14px;
  background: rgba(241, 232, 218, 0.06);
  font-size: 14px;
  line-height: 20px;
  color: var(--color-head);
  white-space: nowrap;
}
.count {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--color-bone);
  color: var(--color-table);
  font-size: 12px;
  font-style: normal;
  font-weight: 600;
  line-height: 20px;
  text-align: center;
}
.remove {
  padding: 0 6px;
  border: 0;
  background: none;
  color: var(--color-muted);
  font-size: 15px;
  line-height: 20px;
  cursor: pointer;
}
.sculpt {
  align-self: flex-start;
  padding: 0 8px;
  border: 1px solid rgba(169, 156, 200, 0.45);
  border-radius: 10px;
  font-size: 12px;
  line-height: 18px;
  color: var(--ink-mist);
  white-space: nowrap;
}
.confirm {
  align-self: flex-start;
}
.key :deep(.keycap) {
  color: var(--color-action-ink);
  border-color: rgba(255, 246, 234, 0.5);
}
</style>
