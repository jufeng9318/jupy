import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/Login.vue'),
      meta: { public: true }
    },
    {
      path: '/',
      component: () => import('@/layouts/MainLayout.vue'),
      children: [
        { path: '', redirect: '/dashboard' },
        {
          path: 'dashboard',
          name: 'dashboard',
          component: () => import('@/views/Dashboard.vue'),
          meta: { title: '总览' }
        },
        {
          path: 'trading',
          name: 'trading',
          component: () => import('@/views/Trading.vue'),
          meta: { title: '交易' }
        },
        {
          path: 'data',
          name: 'data',
          component: () => import('@/views/DataManager.vue'),
          meta: { title: '数据管理' }
        },
        {
          path: 'strategies',
          name: 'strategies',
          component: () => import('@/views/StrategyList.vue'),
          meta: { title: '策略管理' }
        },
        {
          path: 'strategies/:name',
          name: 'strategy-editor',
          component: () => import('@/views/StrategyEditor.vue'),
          meta: { title: '策略编辑' }
        },
        {
          path: 'backtest',
          name: 'backtest',
          component: () => import('@/views/Backtest.vue'),
          meta: { title: '回测' }
        },
        {
          path: 'runs',
          name: 'runs',
          component: () => import('@/views/RunDetail.vue'),
          meta: { title: '回测记录' }
        },
        {
          path: 'strategy-runs',
          name: 'strategy-runs',
          component: () => import('@/views/StrategyRun.vue'),
          meta: { title: '策略运行' }
        },
        {
          path: 'ai',
          name: 'ai',
          component: () => import('@/views/AiAssistant.vue'),
          meta: { title: 'AI 助手' }
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/Settings.vue'),
          meta: { title: '全局配置' }
        }
      ]
    }
  ]
})

router.beforeEach((to, _from, next) => {
  const auth = useAuthStore()

  if (to.meta.public) {
    next()
    return
  }

  if (!auth.isLoggedIn) {
    next({ name: 'login' })
    return
  }

  next()
})

export default router
