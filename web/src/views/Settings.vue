<template>
  <el-card shadow="never">
    <template #header>全局配置</template>

    <el-tabs v-model="active">
      <el-tab-pane
        v-for="(entries, group) in groups"
        :key="group"
        :label="groupLabels[group] || group"
        :name="group"
      >
        <el-alert
          v-if="group === 'wechat'"
          type="info"
          :closable="false"
          class="wechat-tip"
          title="微信推送配置保存在 wechat_setting.json；扫码绑定与后台异步发送将在后续版本提供"
        />

        <el-form label-width="220px" size="small" class="form">
          <el-form-item v-for="(entry, field) in entries" :key="field" :label="`${field} <${entry.type}>`">
            <el-select v-if="entry.type === 'bool'" v-model="entry.value" style="width: 200px">
              <el-option label="True" :value="true" />
              <el-option label="False" :value="false" />
            </el-select>

            <el-select v-else-if="field === 'language'" v-model="entry.value" style="width: 200px">
              <el-option label="zh_CN - 中文" value="zh_CN" />
              <el-option label="en_US - English" value="en_US" />
            </el-select>

            <el-input v-else v-model="entry.value" style="width: 320px" />
          </el-form-item>

          <el-form-item>
            <el-button type="primary" @click="onSave">保存</el-button>
            <el-button v-if="testableGroups.includes(active)" @click="onTest">测试连接</el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <el-tab-pane label="模型配置" name="ai">
        <el-alert
          type="info"
          :closable="false"
          class="ai-tip"
          title="与 AI 助手、智能客服共用同一份模型配置，保存后立即生效"
        />

        <el-form label-width="220px" size="small" class="form">
          <el-form-item label="接口地址（Base URL）">
            <el-input v-model="aiConfig.base_url" placeholder="https://api.openai.com/v1" />
          </el-form-item>
          <el-form-item label="API Key">
            <el-input
              v-model="aiConfig.api_key"
              type="password"
              show-password
              :placeholder="aiConfig.api_key_placeholder"
            />
          </el-form-item>
          <el-form-item label="模型">
            <el-input v-model="aiConfig.model" placeholder="gpt-4o-mini" />
          </el-form-item>
          <el-form-item label="超时（秒）">
            <el-input-number v-model="aiConfig.timeout" :min="5" :max="600" />
          </el-form-item>
          <el-form-item label="最大步数">
            <el-input-number v-model="aiConfig.max_steps" :min="1" :max="50" />
          </el-form-item>
          <el-form-item label="温度">
            <el-input-number v-model="aiConfig.temperature" :min="0" :max="2" :step="0.1" />
          </el-form-item>
          <el-form-item label="Token 预算">
            <el-input-number v-model="aiConfig.token_budget" :min="0" :step="10000" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="aiSaving" @click="onSaveAi">保存</el-button>
            <el-tag v-if="aiConfigured" type="success" class="ai-status">已配置</el-tag>
            <el-tag v-else type="info" class="ai-status">未配置</el-tag>
          </el-form-item>
        </el-form>
      </el-tab-pane>
    </el-tabs>
  </el-card>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import client from '@/api/client'
import type { AiConfigView, SettingGroups } from '@/api/types'

const groups = ref<SettingGroups>({})
const active = ref('')
const aiConfigured = ref(false)
const aiSaving = ref(false)
const aiConfig = reactive({
  base_url: 'https://api.openai.com/v1',
  api_key: '',
  api_key_placeholder: '请输入 API Key',
  model: 'gpt-4o-mini',
  timeout: 120,
  max_steps: 12,
  temperature: 0.2,
  token_budget: 200000
})

const groupLabels: Record<string, string> = {
  font: '字体设置',
  log: '日志设置',
  email: '邮件设置',
  datafeed: '数据服务',
  database: '数据库',
  wechat: '微信推送'
}

const testableGroups: string[] = ['datafeed', 'database', 'email']

async function onSave(): Promise<void> {
  const settings: Record<string, any> = {}

  for (const entries of Object.values(groups.value)) {
    for (const [field, entry] of Object.entries(entries)) {
      settings[field] = entry
    }
  }

  await client.put('/settings', { settings })
  ElMessage.success('已保存，全局配置的修改需要重启后才会生效')
}

async function onTest(): Promise<void> {
  const response = await client.post(`/settings/test/${active.value}`)

  if (response.data.ok) {
    ElMessage.success(response.data.message)
  } else {
    ElMessage.warning(response.data.message)
  }
}

async function loadAiConfig(): Promise<void> {
  const response = await client.get('/ai/settings')
  const config: AiConfigView = response.data

  aiConfig.base_url = config.base_url
  aiConfig.model = config.model
  aiConfig.timeout = config.timeout
  aiConfig.max_steps = config.max_steps
  aiConfig.temperature = config.temperature
  aiConfig.token_budget = config.token_budget
  aiConfig.api_key = ''
  aiConfig.api_key_placeholder = config.api_key_set ? '已保存，留空则不修改' : '请输入 API Key'
  aiConfigured.value = config.configured
}

async function onSaveAi(): Promise<void> {
  aiSaving.value = true

  try {
    const response = await client.put('/ai/settings', {
      base_url: aiConfig.base_url,
      api_key: aiConfig.api_key,
      model: aiConfig.model,
      timeout: aiConfig.timeout,
      max_steps: aiConfig.max_steps,
      temperature: aiConfig.temperature,
      token_budget: aiConfig.token_budget
    })
    const config: AiConfigView = response.data

    aiConfigured.value = config.configured
    aiConfig.api_key = ''
    aiConfig.api_key_placeholder = config.api_key_set ? '已保存，留空则不修改' : '请输入 API Key'
    ElMessage.success('模型配置已保存')
  } catch (error: any) {
    const detail = error?.response?.data?.detail || error?.message || '保存失败'
    ElMessage.error(detail)
  } finally {
    aiSaving.value = false
  }
}

onMounted(async () => {
  groups.value = (await client.get('/settings')).data

  const names: string[] = Object.keys(groups.value)
  if (names.length) {
    active.value = names[0]
  }

  await loadAiConfig()
})
</script>

<style scoped>
.form {
  max-width: 720px;
}

.wechat-tip {
  max-width: 720px;
  margin-bottom: 12px;
}

.ai-tip {
  max-width: 720px;
  margin-bottom: 12px;
}

.ai-status {
  margin-left: 12px;
}
</style>
