<template>
  <div class="ai-page">
    <el-alert
      v-if="!ai.enabled"
      type="warning"
      :closable="false"
      title="AI 助手未启用"
      :description="ai.message"
    />

    <div v-else class="ai-layout">
      <aside class="ai-side">
        <div class="side-head">
          <el-button type="primary" size="small" @click="onCreate">新建会话</el-button>
          <el-button size="small" @click="openSettings">模型配置</el-button>
        </div>

        <el-alert
          v-if="!ai.configured"
          type="warning"
          :closable="false"
          title="尚未配置模型服务"
          description="请点击模型配置填写 base_url 与 api_key"
        />

        <div class="session-list">
          <div
            v-for="session in ai.sessions"
            :key="session.session_id"
            class="session-item"
            :class="{ active: session.session_id === ai.currentId }"
            @click="onSelect(session.session_id)"
          >
            <div class="session-title">{{ session.title || '新会话' }}</div>
            <div class="session-meta">
              {{ session.model }} · {{ formatTime(session.last_message_at) }}
            </div>
            <el-button
              text
              size="small"
              class="session-delete"
              @click.stop="onDelete(session.session_id)"
            >
              删除
            </el-button>
          </div>

          <div v-if="!ai.sessions.length" class="empty-tip">暂无会话，点击新建会话开始</div>
        </div>

        <div class="tools-summary">
          <div class="tools-title">可用工具（{{ ai.tools.length }}）</div>
          <div class="tools-list">
            <el-tag
              v-for="tool in ai.tools"
              :key="tool.name"
              size="small"
              :type="tool.access === 'write' ? 'warning' : 'info'"
            >
              {{ tool.name }}
            </el-tag>
          </div>
        </div>
      </aside>

      <section class="ai-main">
        <div class="context-bar" v-if="context">
          <el-tag closable @close="clearContext">上下文：{{ context }}</el-tag>
        </div>

        <div ref="messageBox" class="messages">
          <div v-for="(message, index) in ai.messages" :key="index" class="msg" :class="message.role">
            <div class="msg-role">{{ roleLabel(message.role) }}</div>
            <div class="msg-content">{{ message.content }}</div>
            <div v-if="message.reason && message.reason !== 'completed'" class="msg-reason">
              {{ message.reason }}
            </div>
          </div>

          <div v-for="(event, index) in ai.events" :key="'e' + index" class="event-line">
            {{ formatEvent(event) }}
          </div>

          <div v-if="!ai.messages.length && !ai.loading" class="empty-tip">
            描述你的需求，例如：分析 600000.SSE 的数据质量并帮我写一个双均线策略
          </div>
        </div>

        <div v-if="pendingProposals.length" class="proposal-area">
          <el-card v-for="proposal in pendingProposals" :key="proposal.proposal_id" shadow="never">
            <template #header>
              <div class="proposal-head">
                <span>
                  待确认：{{ proposal.target_name }}
                  <el-tag size="small" :type="proposal.kind === 'create_strategy' ? 'success' : 'warning'">
                    {{ proposal.kind === 'create_strategy' ? '新建策略' : '修改源码' }}
                  </el-tag>
                </span>
                <span class="proposal-actions">
                  <el-button type="danger" size="small" @click="onReject(proposal)">拒绝</el-button>
                  <el-button type="primary" size="small" @click="onApprove(proposal)">批准写入</el-button>
                </span>
              </div>
            </template>

            <div v-if="proposal.summary" class="proposal-summary">{{ proposal.summary }}</div>

            <div v-if="proposal.violations && proposal.violations.length" class="proposal-violations">
              <el-tag v-for="(v, i) in proposal.violations" :key="i" type="danger" size="small">
                {{ typeof v === 'string' ? v : v.message || v.code }}
              </el-tag>
            </div>

            <pre v-if="diffText(proposal)" class="proposal-diff">{{ diffText(proposal) }}</pre>
          </el-card>
        </div>

        <div class="composer">
          <el-input
            v-model="input"
            type="textarea"
            :rows="3"
            :disabled="ai.loading"
            placeholder="描述你的需求，Ctrl+Enter 发送"
            @keydown.ctrl.enter="onSend"
          />
          <div class="composer-bar">
            <el-switch v-model="ai.allowWrite" active-text="允许写策略/回测" />
            <span class="hint">写操作仅生成提案，需人工确认后才写入</span>
            <el-button type="primary" :loading="ai.loading" @click="onSend">发送</el-button>
          </div>
        </div>
      </section>
    </div>

    <el-dialog v-model="settingsVisible" title="模型配置" width="520px">
      <el-form label-width="110px">
        <el-form-item label="Base URL">
          <el-input v-model="settings.base_url" placeholder="https://api.openai.com/v1" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input
            v-model="settings.api_key"
            type="password"
            show-password
            :placeholder="settings.api_key_placeholder"
          />
        </el-form-item>
        <el-form-item label="模型">
          <el-input v-model="settings.model" placeholder="gpt-4o-mini" />
        </el-form-item>
        <el-form-item label="超时（秒）">
          <el-input-number v-model="settings.timeout" :min="5" :max="600" />
        </el-form-item>
        <el-form-item label="最大步数">
          <el-input-number v-model="settings.max_steps" :min="1" :max="50" />
        </el-form-item>
        <el-form-item label="温度">
          <el-input-number v-model="settings.temperature" :min="0" :max="2" :step="0.1" />
        </el-form-item>
        <el-form-item label="Token 预算">
          <el-input-number v-model="settings.token_budget" :min="0" :step="10000" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="settingsVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveSettings">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import wsClient from '@/api/ws'
import type { AiEvent, AiProposal } from '@/api/types'
import { useAiStore } from '@/stores/ai'

const ai = useAiStore()
const route = useRoute()

const input = ref('')
const messageBox = ref<HTMLElement | null>(null)
const settingsVisible = ref(false)
const saving = ref(false)
const context = ref(String(route.query.context || ''))

const settings = reactive({
  base_url: '',
  api_key: '',
  api_key_placeholder: '已保存，留空则不修改',
  model: '',
  timeout: 120,
  max_steps: 12,
  temperature: 0.2,
  token_budget: 200000
})

const pendingProposals = computed<AiProposal[]>(() => {
  return ai.proposals.filter(item => item.status === 'pending')
})

function roleLabel(role: string): string {
  if (role === 'user') return '用户'
  if (role === 'assistant') return '助手'
  if (role === 'tool') return '工具'
  return role
}

function formatTime(ts: number): string {
  if (!ts) return ''
  return new Date(ts * 1000).toLocaleString()
}

function diffText(proposal: AiProposal): string {
  const diff = proposal.diff
  if (!diff) return ''
  if (typeof diff === 'string') return diff
  return diff.diff || ''
}

function formatEvent(event: AiEvent): string {
  if (event.kind === 'tool_start') {
    return `调用工具 ${event.payload.name}`
  }
  if (event.kind === 'tool_end') {
    return `工具 ${event.payload.name} ${event.payload.ok ? '完成' : '失败'}`
  }
  if (event.kind === 'error') {
    return `错误：${event.payload.message}`
  }
  if (event.kind === 'message') {
    return '模型已返回内容'
  }
  return event.kind
}

function clearContext(): void {
  context.value = ''
}

function scrollToBottom(): void {
  nextTick(() => {
    if (messageBox.value) {
      messageBox.value.scrollTop = messageBox.value.scrollHeight
    }
  })
}

async function onCreate(): Promise<void> {
  const session = await ai.createSession('新会话')
  await ai.selectSession(session.session_id)
}

async function onSelect(sessionId: string): Promise<void> {
  await ai.selectSession(sessionId)
  scrollToBottom()
}

async function onDelete(sessionId: string): Promise<void> {
  await ai.deleteSession(sessionId)
}

async function onSend(): Promise<void> {
  const message = input.value.trim()
  if (!message || ai.loading) return

  input.value = ''

  try {
    const result = await ai.send(message, context.value)
    if (result.error) {
      ElMessage.warning(result.error)
    }
  } catch (error: any) {
    const detail = error?.response?.data?.detail || error?.message || '请求失败'
    ElMessage.error(detail)
  }

  scrollToBottom()
}

async function onApprove(proposal: AiProposal): Promise<void> {
  try {
    await ai.approve(proposal.proposal_id)
    ElMessage.success('已批准并写入策略')
  } catch (error: any) {
    const detail = error?.response?.data?.detail || error?.message || '批准失败'
    ElMessage.error(detail)
  }
}

async function onReject(proposal: AiProposal): Promise<void> {
  try {
    await ai.reject(proposal.proposal_id)
    ElMessage.info('已拒绝该提案')
  } catch (error: any) {
    const detail = error?.response?.data?.detail || error?.message || '拒绝失败'
    ElMessage.error(detail)
  }
}

function openSettings(): void {
  const config = ai.config
  settings.base_url = config?.base_url || 'https://api.openai.com/v1'
  settings.model = config?.model || 'gpt-4o-mini'
  settings.timeout = config?.timeout || 120
  settings.max_steps = config?.max_steps || 12
  settings.temperature = config?.temperature ?? 0.2
  settings.token_budget = config?.token_budget ?? 200000
  settings.api_key = ''
  settings.api_key_placeholder = config?.api_key_set ? '已保存，留空则不修改' : '请输入 API Key'
  settingsVisible.value = true
}

async function saveSettings(): Promise<void> {
  saving.value = true

  try {
    await ai.saveConfig({ ...settings })
    settingsVisible.value = false
    ElMessage.success('模型配置已保存')
    await ai.fetchStatus()
  } catch (error: any) {
    const detail = error?.response?.data?.detail || error?.message || '保存失败'
    ElMessage.error(detail)
  } finally {
    saving.value = false
  }
}

function handleAiEvent(message: any): void {
  if (!ai.currentId || message.key !== ai.currentId) {
    return
  }
  ai.pushEvent(message.data as AiEvent)
  scrollToBottom()
}

watch(() => ai.messages.length, scrollToBottom)

onMounted(async () => {
  wsClient.subscribe(['ai'])
  wsClient.on('ai', handleAiEvent)

  try {
    await ai.fetchStatus()
    if (ai.enabled) {
      await ai.fetchTools()
      await ai.fetchSessions()
      if (ai.sessions.length && !ai.currentId) {
        await ai.selectSession(ai.sessions[0].session_id)
      }
    }
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || error?.message || '加载失败')
  }
})

onUnmounted(() => {
  wsClient.off('ai', handleAiEvent)
  wsClient.unsubscribe(['ai'])
})
</script>

<style scoped>
.ai-page {
  height: 100%;
  display: flex;
  flex-direction: column;
}

.ai-layout {
  flex: 1;
  display: flex;
  gap: 12px;
  min-height: 0;
}

.ai-side {
  width: 260px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  border-right: 1px solid var(--el-border-color);
  padding-right: 12px;
}

.side-head {
  display: flex;
  gap: 8px;
}

.session-list {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.session-item {
  position: relative;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  border: 1px solid transparent;
}

.session-item:hover {
  background: var(--el-fill-color-light);
}

.session-item.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.session-title {
  font-weight: 600;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-meta {
  font-size: 11px;
  color: var(--el-text-color-secondary);
  margin-top: 2px;
}

.session-delete {
  position: absolute;
  right: 4px;
  top: 6px;
  display: none;
}

.session-item:hover .session-delete {
  display: inline-flex;
}

.tools-summary {
  border-top: 1px solid var(--el-border-color);
  padding-top: 8px;
}

.tools-title {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 6px;
}

.tools-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  max-height: 150px;
  overflow-y: auto;
}

.ai-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.context-bar {
  margin-bottom: 8px;
}

.messages {
  flex: 1;
  overflow-y: auto;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 200px;
}

.msg {
  padding: 8px 12px;
  border-radius: 6px;
  max-width: 85%;
  white-space: pre-wrap;
  word-break: break-word;
}

.msg.user {
  align-self: flex-end;
  background: var(--el-color-primary-light-9);
}

.msg.assistant {
  align-self: flex-start;
  background: var(--el-fill-color-light);
}

.msg.tool {
  align-self: flex-start;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.msg-role {
  font-size: 11px;
  color: var(--el-text-color-secondary);
  margin-bottom: 4px;
}

.msg-content {
  font-size: 13px;
  line-height: 1.6;
}

.msg-reason {
  margin-top: 4px;
  font-size: 11px;
  color: var(--el-color-warning);
}

.event-line {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.empty-tip {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  padding: 12px;
  text-align: center;
}

.proposal-area {
  margin-top: 8px;
  max-height: 320px;
  overflow-y: auto;
}

.proposal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.proposal-summary {
  font-size: 13px;
  margin-bottom: 6px;
}

.proposal-violations {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-bottom: 6px;
}

.proposal-diff {
  background: var(--el-fill-color-lighter);
  padding: 8px;
  border-radius: 4px;
  font-size: 12px;
  max-height: 200px;
  overflow: auto;
  white-space: pre-wrap;
}

.composer {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.composer-bar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  flex: 1;
}
</style>
