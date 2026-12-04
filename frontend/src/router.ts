import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'

const AppRoute = { component: App }

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', ...AppRoute },
    { path: '/login', ...AppRoute },
    { path: '/setup', ...AppRoute },
    { path: '/forgot', ...AppRoute },
    { path: '/reset', ...AppRoute },
    { path: '/invite', ...AppRoute },
    { path: '/:pathMatch(.*)*', redirect: '/' }
  ]
})

export default router
