import { createRouter, createWebHistory } from 'vue-router';
import DebugPage from '../pages/DebugPage.vue';
import MapPage from '../pages/MapPage.vue';

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: DebugPage },
    { path: '/map', component: MapPage }
  ]
});
