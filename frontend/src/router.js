import { createRouter, createWebHistory } from 'vue-router'

import RunDetailView from './views/RunDetailView.vue'
import AlertsView from './views/AlertsView.vue'
import RunsView from './views/RunsView.vue'
import ScenariosView from './views/ScenariosView.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/runs' },
    { path: '/runs', component: RunsView },
    { path: '/runs/:runId', component: RunDetailView },
    { path: '/scenarios', component: ScenariosView },
    { path: '/alerts', component: AlertsView }
  ]
})
