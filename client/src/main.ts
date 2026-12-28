import './styles/tokens.css';
import './styles/base.css';
import { createApp } from 'vue';
import { unlockOnFirstGesture } from './audio/unlockOnFirstGesture';
import App from './App.vue';
import { router } from './router';
import { pinia } from './stores';

unlockOnFirstGesture();
createApp(App).use(pinia).use(router).mount('#app');
