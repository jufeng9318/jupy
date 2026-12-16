<template>
  <el-card shadow="never">
    <template #header>策略列表</template>

    <div class="toolbar">
      <el-button type="primary" size="small" @click="dialogVisible = true">新建策略</el-button>
      <el-button size="small" @click="importVisible = true">导入策略</el-button>
      <el-button size="small" @click="strategyStore.fetchStrategies()">刷新</el-button>
    </div>

    <el-table :data="strategyStore.strategies" size="small" border stripe highlight-current-row @current-change="onSelect">
      <el-table-column prop="name" label="策略名称" width="200" />
      <el-table-column prop="class_name" label="策略类" width="220" />
      <el-table-column label="默认参数" min-width="260">
        <template #default="{ row }">
          <span v-for="(value, key) in row.setting" :key="key" class="param">
            {{ key }}={{ value }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="180">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="onEdit(row.name)">编辑</el-button>
          <el-button link type="danger" size="small" @click="onDelete(row.name)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="新建策略" width="420px">
      <el-form label-width="90px" size="small">
        <el-form-item label="策略名称">
          <el-input v-model="newName" placeholder="如 my_alpha" />
        </el-form-item>
      </el-form>
      <div class="dialog-tip">将基于 AlphaStrategy 自动生成源码模板，创建后可在编辑页修改。</div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="onCreate">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importVisible" title="导入策略" width="640px">
      <el-form label-width="90px" size="small">
        <el-form-item label="策略名称">
          <el-input v-model="importName" placeholder="如 my_alpha" />
        </el-form-item>
        <el-form-item label="本地文件">
          <input type="file" accept=".py" @change="onFilePicked" />
        </el-form-item>
        <el-form-item label="源码">
          <el-input
            v-model="importSource"
            type="textarea"
            :rows="14"
            spellcheck="false"
            placeholder="粘贴策略源码，或通过上方选择 .py 文件"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" @click="onImport">导入</el-button>
      </template>
    </el-dialog>
  </el-card>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useStrategyStore } from '@/stores/strategy'

const router = useRouter()
const strategyStore = useStrategyStore()

const dialogVisible = ref(false)
const newName = ref('')
const importVisible = ref(false)
const importName = ref('')
const importSource = ref('')

function onSelect(row: any): void {
  if (row) {
    strategyStore.current = row.name
  }
}

function onEdit(name: string): void {
  router.push({ name: 'strategy-editor', params: { name } })
}

async function onDelete(name: string): Promise<void> {
  await ElMessageBox.confirm(`确认删除策略 ${name}？`, '提示', { type: 'warning' })
  await strategyStore.remove(name)
  ElMessage.success('已删除')
}

async function onCreate(): Promise<void> {
  if (!newName.value) {
    ElMessage.warning('请输入策略名称')
    return
  }

  await strategyStore.create(newName.value, '')
  dialogVisible.value = false
  newName.value = ''
  ElMessage.success('创建成功')
}

function onFilePicked(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]

  if (!file) {
    return
  }

  const reader = new FileReader()
  reader.onload = () => {
    importSource.value = String(reader.result || '')
    if (!importName.value) {
      importName.value = file.name.replace(/\.py$/, '')
    }
  }
  reader.readAsText(file, 'utf-8')
}

async function onImport(): Promise<void> {
  if (!importName.value) {
    ElMessage.warning('请输入策略名称')
    return
  }

  if (!importSource.value.trim()) {
    ElMessage.warning('请选择文件或粘贴策略源码')
    return
  }

  await strategyStore.importStrategy(importName.value, importSource.value)
  importVisible.value = false
  importName.value = ''
  importSource.value = ''
  ElMessage.success('导入成功')
}

onMounted(() => strategyStore.fetchStrategies())
</script>

<style scoped>
.toolbar {
  margin-bottom: 8px;
  display: flex;
  gap: 8px;
}

.param {
  margin-right: 12px;
  color: #909399;
  font-size: 12px;
}

.dialog-tip {
  color: #909399;
  font-size: 12px;
}
</style>
