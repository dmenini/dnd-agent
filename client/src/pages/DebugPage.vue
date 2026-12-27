<script setup lang="ts">
import { onMounted, ref } from 'vue';
import type { Choice } from '../protocol/protocol';
import { choiceFromOption, type Option } from '../services/choices';
import { useGameStore } from '../stores/GameStore';

const store = useGameStore();
const joinId = ref('');
const dmView = ref(false);

onMounted(() => {
  store.connect();
});

function pick(option: Option): void {
  const choice: Choice | null = choiceFromOption(option);
  if (choice !== null) {
    store.choose(choice);
  }
}
</script>

<template>
  <main>
    <h1>Debug</h1>
    <p>Status: {{ store.status }} | Game: {{ store.gameId ?? 'none' }}</p>
    <p>
      <button data-test="new-game" @click="store.newGame()">New game</button>
      <input v-model="joinId" placeholder="game id" />
      <button
        data-test="join"
        :disabled="joinId === ''"
        @click="store.join(joinId)"
      >
        Join
      </button>
      <label>
        <input
          v-model="dmView"
          type="checkbox"
          data-test="dm-view"
          @change="store.setView(dmView)"
        />
        DM view
      </label>
    </p>
    <p v-if="store.lastError" data-test="error">
      {{ store.lastError.code }}: {{ store.lastError.message }}
    </p>
    <section v-if="store.prompt">
      <h2>
        {{ store.prompt.pending.actor }} ({{ store.prompt.pending.kind }})
      </h2>
      <button
        v-for="(option, index) in store.prompt.pending.options"
        :key="index"
        data-test="option"
        :disabled="choiceFromOption(option) === null"
        @click="pick(option)"
      >
        {{ option.label }}
      </button>
    </section>
    <h2>View</h2>
    <pre data-test="view">{{ JSON.stringify(store.view, null, 2) }}</pre>
    <h2>Log</h2>
    <pre data-test="log">{{ JSON.stringify(store.log, null, 2) }}</pre>
  </main>
</template>
