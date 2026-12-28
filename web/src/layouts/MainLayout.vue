<template>
  <el-container class="layout">
    <el-aside width="200px" class="aside">
      <div class="brand">VeighNa Web</div>
      <el-menu :default-active="route.path" router background-color="#1f2430" text-color="#c9d1d9" active-text-color="#409eff">
        <el-menu-item index="/dashboard">总览</el-menu-item>
        <el-menu-item index="/data">数据管理</el-menu-item>
        <el-menu-item index="/trading">交易</el-menu-item>
        <el-menu-item index="/strategies">策略管理</el-menu-item>
        <el-menu-item index="/backtest">回测</el-menu-item>
        <el-menu-item index="/runs">回测记录</el-menu-item>
        <el-menu-item index="/strategy-runs">策略运行</el-menu-item>
        <el-menu-item index="/ai">AI 助手</el-menu-item>
        <el-menu-item index="/settings">全局配置</el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="header">
        <span class="title">{{ route.meta.title || 'VeighNa' }}</span>
        <el-dropdown @command="onCommand">
          <span class="user">{{ auth.profile?.username || '未登录' }}<el-icon><arrow-down /></el-icon></span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="logout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>

      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>

    <SupportAssistant />
  </el-container>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown } from '@element-plus/icons-vue'
import SupportAssistant from '@/components/SupportAssistant.vue'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

onMounted(async () => {
  if (!auth.token || auth.profile) {
    return
  }

  try {
    await auth.fetchProfile()
  } catch {
    auth.logout()
    router.push({ name: 'login' })
  }
})

function onCommand(command: string): void {
  if (command === 'logout') {
    auth.logout()
    router.push({ name: 'login' })
  }
}
</script>

<style scoped>
.layout {
  height: 100vh;
}

.aside {
  background-color: #1f2430;
}

.brand {
  height: 60px;
  line-height: 60px;
  text-align: center;
  color: #fff;
  font-weight: 600;
  letter-spacing: 1px;
}

.aside :deep(.el-menu) {
  border-right: none;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background-color: #fff;
  border-bottom: 1px solid #e4e7ed;
}

.title {
  font-size: 16px;
  font-weight: 600;
}

.user {
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.main {
  background-color: #f5f7fa;
  padding: 16px;
  overflow: auto;
}
</style>
