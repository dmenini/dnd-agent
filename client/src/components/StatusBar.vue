<script setup lang="ts">
import type { SocketStatus } from '../services/GameSocket';
import InfoPill from './ui/InfoPill.vue';

defineProps<{
  status: SocketStatus;
  error: { code: string; message: string } | null;
}>();
</script>

<template>
  <div class="status">
    <InfoPill v-if="status !== 'open'" dashed data-test="connection"
      >Reconnecting to the table…</InfoPill
    >
    <InfoPill v-if="error" tone="danger" data-test="error"
      >{{ error.code }}: {{ error.message }}</InfoPill
    >
  </div>
</template>

<style scoped>
.status {
  display: flex;
  gap: 8px;
  align-items: center;
}
</style>
