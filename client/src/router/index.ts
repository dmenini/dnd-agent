import { createRouter, createWebHistory } from 'vue-router';
import DebugPage from '../pages/DebugPage.vue';

export const router = createRouter({
  history: createWebHistory(),
  routes: [{ path: '/', component: DebugPage }]
});
