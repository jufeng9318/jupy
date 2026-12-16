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
    </el-tabs>
  </el-card>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import client from '@/api/client'
import type { SettingGroups } from '@/api/types'

const groups = ref<SettingGroups>({})
const active = ref('')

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

onMounted(async () => {
  groups.value = (await client.get('/settings')).data

  const names: string[] = Object.keys(groups.value)
  if (names.length) {
    active.value = names[0]
  }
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
</style>
