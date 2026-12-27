import { createApp } from 'vue';
import { createRouter, createWebHistory } from 'vue-router';
import App from './App.vue';
import { pinia } from './stores';

const router = createRouter({
  history: createWebHistory(),
  routes: []
});

createApp(App).use(pinia).use(router).mount('#app');
