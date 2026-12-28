<script setup lang="ts">
import { computed } from 'vue';
import { STRINGS } from '../strings';
import type { SheetModel } from '../screen/sheet';
import HpTrack from './ui/HpTrack.vue';
import TokenMedallion from './ui/TokenMedallion.vue';
import InfoPill from './ui/InfoPill.vue';

const props = defineProps<{ sheet: SheetModel | null }>();

const slotGroups = computed(() => {
  const groups = new Map<number, boolean[]>();
  for (const slot of props.sheet?.slots ?? []) {
    groups.set(slot.level, [...(groups.get(slot.level) ?? []), slot.spent]);
  }
  return [...groups].map(([level, spent]) => ({ level, spent }));
});
</script>

<template>
  <section v-if="sheet" class="sheet" data-test="sheet">
    <header class="head">
      <TokenMedallion
        side="hero"
        :tone="sheet.tone"
        :label="sheet.name.charAt(0).toUpperCase()"
        size="lg"
      />
      <h3 class="name" :class="{ numbered: /\d/.test(sheet.name) }">
        {{ sheet.name }}
      </h3>
      <span class="armor"
        ><b>{{ sheet.ac }}</b> {{ STRINGS.sheet.armorClass }}</span
      >
    </header>
    <HpTrack :percent="sheet.hpPercent" :tone="sheet.tone" />
    <p class="hp">
      <b>{{ sheet.hp }}</b> / {{ sheet.maxHp }} {{ STRINGS.sheet.hitPoints }}
    </p>
    <p v-if="slotGroups.length > 0" class="slots" data-test="sheet-slots">
      <span v-for="group in slotGroups" :key="group.level" class="slot-group">
        <b>{{ STRINGS.sheet.slotLevel(group.level) }}</b>
        <i
          v-for="(spent, index) in group.spent"
          :key="index"
          class="diamond"
          :class="{ spent }"
          data-test="slot-diamond"
        ></i>
      </span>
    </p>
    <p v-for="fact in sheet.facts" :key="fact" class="fact">{{ fact }}</p>
    <p class="conditions">
      <InfoPill v-for="condition in sheet.conditions" :key="condition">{{
        condition
      }}</InfoPill>
      <span v-if="sheet.conditions.length === 0">{{
        STRINGS.sheet.noConditions
      }}</span>
    </p>
    <ul v-if="sheet.party.length > 0" class="party">
      <li v-for="row in sheet.party" :key="row.id" data-test="party-row">
        <TokenMedallion
          side="hero"
          :tone="row.tone"
          :label="row.name.charAt(0).toUpperCase()"
          size="sm"
        />
        <span class="who">{{ row.name }}</span>
        <span v-if="row.deathSaves" class="saves" data-test="death-saves">
          <i
            v-for="index in 3"
            :key="`s${index}`"
            class="dot good"
            :class="{ filled: index <= row.deathSaves.successes }"
          ></i>
          <i
            v-for="index in 3"
            :key="`f${index}`"
            class="dot bad"
            :class="{ filled: index <= row.deathSaves.failures }"
          ></i>
        </span>
        <span v-else class="state">
          <span v-if="row.hp !== null" class="row-hp"
            >{{ row.hp }} / {{ row.maxHp }}</span
          >{{ row.health }}
        </span>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.sheet {
  padding: 14px 16px;
  border-radius: 10px;
  background: var(--color-raised);
  box-shadow: var(--shadow-raised);
}
.head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.name {
  flex: 1;
  margin: 0;
  font-family: var(--font-display);
  font-weight: 400;
  font-size: 20px;
  color: var(--color-head);
}
.name.numbered {
  font-family: var(--font-body);
  font-weight: 600;
}
.armor {
  font-size: 12px;
  color: var(--color-muted);
}
.armor b {
  font-size: 20px;
  color: var(--color-head);
  margin-right: 2px;
}
.hp {
  margin: 6px 0;
  font-size: 14px;
  color: var(--color-muted);
}
.hp b {
  color: var(--color-head);
}
.slots {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: 6px 0;
  font-size: 12px;
  color: var(--color-muted);
}
.slot-group {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.slot-group b {
  margin-right: 2px;
  font-weight: 400;
}
.diamond {
  width: 9px;
  height: 9px;
  box-sizing: border-box;
  border: 1.5px solid var(--color-mist);
  background: var(--color-mist);
  transform: rotate(45deg);
}
.diamond.spent {
  background: transparent;
}
.row-hp {
  margin-right: 8px;
}
.fact {
  margin: 2px 0;
  font-size: 12px;
  color: var(--color-muted);
}
.conditions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--color-muted);
}
.party {
  list-style: none;
  margin: 12px 0 0;
  padding: 10px 0 0;
  border-top: 1px solid var(--line);
}
.party li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 3px 0;
  font-size: 14px;
}
.who {
  flex: 1;
}
.state {
  font-size: 12px;
  color: var(--color-muted);
}
.saves {
  display: inline-flex;
  gap: 4px;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: 1px solid var(--color-muted);
}
.dot.good.filled {
  background: var(--color-good);
  border-color: var(--color-good);
}
.dot.bad.filled {
  background: var(--color-danger);
  border-color: var(--color-danger);
}
</style>
