<script setup lang="ts">
import { onMounted } from 'vue';
import MapBoard from '../components/MapBoard.vue';
import { useGameStore } from '../stores/GameStore';

const store = useGameStore();

onMounted(() => {
  store.connect();
});
</script>

<template>
  <main class="map-page">
    <button v-if="!store.view" data-test="new-game" @click="store.newGame()">
      New game
    </button>
    <MapBoard :view="store.view" />
  </main>
</template>

<style scoped>
.map-page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  padding: 16px;
  box-sizing: border-box;
  gap: 12px;
}
</style>
