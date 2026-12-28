<script setup lang="ts">
import { STRINGS } from '../strings';
import type { SocketStatus } from '../services/GameSocket';
import InfoPill from './ui/InfoPill.vue';
import SoundToggle from './SoundToggle.vue';

defineProps<{
  status: SocketStatus;
  error: { code: string; message: string } | null;
}>();
</script>

<template>
  <div class="status">
    <InfoPill v-if="status !== 'open'" dashed data-test="connection">{{
      status === 'connecting'
        ? STRINGS.status.connecting
        : STRINGS.status.reconnecting
    }}</InfoPill>
    <InfoPill
      v-if="error"
      tone="danger"
      class="error"
      :title="error.message"
      data-test="error"
      >{{ error.code }}: {{ error.message }}</InfoPill
    >
    <SoundToggle />
  </div>
</template>

<style scoped>
.error {
  max-width: 300px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.status {
  display: flex;
  gap: 8px;
  align-items: center;
}
</style>
