import { createRouter, createWebHistory } from 'vue-router';
import DebugPage from '../pages/DebugPage.vue';
import GameScreen from '../pages/GameScreen.vue';

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: GameScreen },
    { path: '/debug', component: DebugPage },
    { path: '/map', redirect: '/' }
  ]
});
