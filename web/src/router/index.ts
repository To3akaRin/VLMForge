import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'overview', component: () => import('@/pages/OverviewPage.vue') },
    { path: '/datasets', name: 'datasets', component: () => import('@/pages/DatasetsPage.vue') },
    {
      path: '/experiments',
      name: 'experiments',
      component: () => import('@/pages/ExperimentsPage.vue'),
    },
    {
      path: '/experiments/new',
      name: 'experiment-new',
      component: () => import('@/pages/ExperimentWizardPage.vue'),
    },
    { path: '/runs', name: 'runs', component: () => import('@/pages/RunsPage.vue') },
    {
      path: '/runs/:runId',
      name: 'run-decision',
      component: () => import('@/pages/RunDecisionPage.vue'),
      props: true,
    },
    {
      path: '/reviews/:reviewId',
      name: 'blind-review',
      component: () => import('@/pages/BlindReviewPage.vue'),
      props: true,
    },
    { path: '/reports', name: 'reports', component: () => import('@/pages/ReportsPage.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

export default router
