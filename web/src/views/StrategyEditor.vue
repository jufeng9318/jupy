<template>
  <el-row :gutter="16">
    <el-col :span="14">
      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <span>源码编辑 - {{ strategyStore.current }}</span>
            <div>
              <el-button size="small" @click="onAskAi">AI 助手</el-button>
              <el-button size="small" @click="onCheck">语法检查</el-button>
              <el-button size="small" @click="onSave">保存</el-button>
              <el-button size="small" type="primary" @click="onSaveAndReload">保存并重载</el-button>
              <el-button size="small" @click="onReload">策略重载</el-button>
            </div>
          </div>
        </template>

        <el-input v-model="source" type="textarea" class="editor" :rows="30" spellcheck="false" />
      </el-card>
    </el-col>

    <el-col :span="10">
      <el-card shadow="never">
        <template #header>参数设置</template>

        <el-table :data="parameterRows" size="small" border stripe>
          <el-table-column prop="key" label="参数名" width="150" />
          <el-table-column prop="type" label="类型" width="90" />
          <el-table-column prop="default" label="默认值" width="110" />
          <el-table-column label="当前值">
            <template #default="{ row }">
              <el-input v-model="row.value" size="small" />
            </template>
          </el-table-column>
        </el-table>

        <el-button type="primary" size="small" class="apply" @click="onApplyParams">应用为默认值</el-button>
      </el-card>
    </el-col>
  </el-row>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useStrategyStore } from '@/stores/strategy'

const route = useRoute()
const router = useRouter()
const strategyStore = useStrategyStore()

const source = ref('')

const parameterRows = ref<any[]>([])

watch(() => route.params.name, async name => {
  if (name) {
    await strategyStore.select(String(name))
    source.value = strategyStore.source
    syncParameters()
  }
})

function syncParameters(): void {
  parameterRows.value = Object.entries(strategyStore.parameters).map(([key, info]) => ({
    key,
    type: info.type,
    default: info.default,
    value: info.default
  }))
}

function onAskAi(): void {
  const name: string = strategyStore.current || String(route.params.name || '')
  if (!name) {
    return
  }

  router.push({ path: '/ai', query: { context: `策略 ${name}` } })
}

async function onCheck(): Promise<void> {
  try {
    const result: any = await strategyStore.checkSource(source.value)
    ElMessage.success(`检查通过，策略类：${result.class_name}`)
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

async function onSave(): Promise<void> {
  await strategyStore.saveSource(source.value)
  ElMessage.success('已保存')
}

async function onSaveAndReload(): Promise<void> {
  await strategyStore.saveSource(source.value)
  await strategyStore.reload()
  syncParameters()
  ElMessage.success('已保存并重载')
}

async function onReload(): Promise<void> {
  await strategyStore.reload()
  await strategyStore.select(strategyStore.current)
  source.value = strategyStore.source
  syncParameters()
  ElMessage.success('已重载')
}

async function onApplyParams(): Promise<void> {
  const setting: Record<string, any> = {}

  for (const row of parameterRows.value) {
    setting[row.key] = convert(row.value, row.type)
  }

  await strategyStore.updateSetting(setting)
  ElMessage.success('已应用为默认值')
}

function convert(value: any, type: string): any {
  if (type === 'bool') {
    return value === true || value === 'True' || value === 'true'
  }

  if (type === 'int') {
    return parseInt(String(value), 10)
  }

  if (type === 'float') {
    return parseFloat(String(value))
  }

  return value
}

onMounted(async () => {
  const name: string = String(route.params.name || '')

  if (name) {
    await strategyStore.select(name)
    source.value = strategyStore.source
    syncParameters()
  }
})
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.editor :deep(textarea) {
  font-family: Consolas, Monaco, monospace;
  font-size: 13px;
  line-height: 1.6;
}

.apply {
  margin-top: 12px;
}
</style>
