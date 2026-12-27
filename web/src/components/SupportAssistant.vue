<template>
  <div class="support-root">
    <el-button class="support-fab" type="primary" round @click="openPanel">
      <el-icon class="fab-icon"><Service /></el-icon>
      智能客服
    </el-button>

    <el-drawer
      v-model="visible"
      title="AI 智能客服"
      direction="rtl"
      size="420px"
      class="support-drawer"
    >
      <div class="support-body">
        <div class="support-toolbar">
          <span class="support-mode">
            {{ status.configured ? `模型：${status.model || '已配置'}` : '内置常见问题模式' }}
          </span>
          <el-button size="small" text :disabled="loading" @click="resetConversation">
            新对话
          </el-button>
        </div>

        <el-alert
          v-if="!status.configured && status.message"
          type="info"
          :closable="false"
          class="support-alert"
          :title="status.message"
        />

        <div ref="messageBox" class="support-messages">
          <div class="support-welcome">
            你好，我是 VeighNa 智能客服。可以问我平台怎么用，也可以让我查看你的数据、交易接口和回测状态（只读）。
          </div>

          <div
            v-for="(message, index) in messages"
            :key="index"
            class="support-msg"
            :class="message.role"
          >
            <div class="support-role">{{ message.role === 'user' ? '我' : '智能客服' }}</div>
            <div class="support-text">{{ message.content }}</div>
            <div v-if="message.toolNames && message.toolNames.length" class="support-tools">
              <el-tag v-for="name in message.toolNames" :key="name" size="small" type="info">
                {{ name }}
              </el-tag>
            </div>
            <div v-if="message.suggestions && message.suggestions.length" class="support-suggestions">
              <el-button
                v-for="item in message.suggestions"
                :key="item.path + item.label"
                size="small"
                plain
                type="primary"
                @click="goto(item.path)"
              >
                {{ item.label }}
              </el-button>
            </div>
          </div>

          <div v-if="loading" class="support-msg assistant">
            <div class="support-role">智能客服</div>
            <div class="support-text">正在思考...</div>
          </div>

          <div v-if="!messages.length && quickQuestions.length" class="support-quick">
            <div class="quick-title">常见问题</div>
            <el-button
              v-for="item in quickQuestions"
              :key="item.id"
              class="quick-item"
              size="small"
              plain
              @click="onQuick(item.question)"
            >
              {{ item.question }}
            </el-button>
          </div>
        </div>

        <div class="support-composer">
          <el-input
            v-model="input"
            type="textarea"
            :rows="2"
            resize="none"
            :disabled="loading"
            placeholder="输入问题，Ctrl+Enter 发送"
            @keydown.ctrl.enter="onSend"
          />
          <div class="composer-bar">
            <span class="composer-hint">只读查询，不会修改数据或下单</span>
            <el-button type="primary" size="small" :loading="loading" @click="onSend">
              发送
            </el-button>
          </div>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Service } from '@element-plus/icons-vue'
import client from '@/api/client'
import type {
  SupportChatResult,
  SupportMessage,
  SupportStatus,
  SupportToolCall
} from '@/api/types'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const visible = ref(false)
const loading = ref(false)
const input = ref('')
const messages = ref<SupportMessage[]>([])
const sessionId = ref('')
const messageBox = ref<HTMLElement | null>(null)
const status = ref<SupportStatus>({
  available: true,
  configured: false,
  model: '',
  message: '',
  quick_questions: []
})

const quickQuestions = computed(() => status.value.quick_questions || [])
const storageKey = computed(() => `vnpy_support_${auth.profile?.user_id || 'guest'}`)

function restore(): void {
  messages.value = []
  sessionId.value = ''

  const raw: string | null = localStorage.getItem(storageKey.value)

  if (!raw) {
    return
  }

  try {
    const data: any = JSON.parse(raw)
    sessionId.value = String(data.session_id || '')
    messages.value = Array.isArray(data.messages) ? data.messages : []
  } catch {
    localStorage.removeItem(storageKey.value)
  }
}

function persist(): void {
  localStorage.setItem(
    storageKey.value,
    JSON.stringify({
      session_id: sessionId.value,
      messages: messages.value.slice(-50)
    })
  )
}

watch(storageKey, (key: string, previous: string | undefined) => {
  if (key === previous) {
    return
  }

  restore()
})

onMounted(async () => {
  restore()
  await fetchStatus()
})

async function fetchStatus(): Promise<void> {
  try {
    const response = await client.get('/ai/support/status')
    status.value = response.data
  } catch {
    // The shared interceptor reports the error
  }
}

function openPanel(): void {
  visible.value = true
  fetchStatus()
}

async function scrollToBottom(): Promise<void> {
  await nextTick()

  if (messageBox.value) {
    messageBox.value.scrollTop = messageBox.value.scrollHeight
  }
}

async function onSend(): Promise<void> {
  const text: string = input.value.trim()

  if (!text || loading.value) {
    return
  }

  input.value = ''
  messages.value.push({ role: 'user', content: text })
  loading.value = true
  persist()
  await scrollToBottom()

  try {
    const response = await client.post(
      '/ai/support/chat',
      {
        message: text,
        session_id: sessionId.value,
        page: route.path,
        context: ''
      },
      { timeout: 300000 }
    )
    const result: SupportChatResult = response.data
    sessionId.value = result.session_id

    const toolNames: string[] = (result.tool_calls || [])
      .map((call: SupportToolCall) => String(call.name || ''))
      .filter((name: string) => Boolean(name))

    let content: string = result.answer || '暂时没有答案，请稍后再试。'

    if (result.warning) {
      content = `${content}\n\n（模型服务异常，已回退到内置解答：${result.warning}）`
    }

    messages.value.push({
      role: 'assistant',
      content,
      suggestions: result.suggestions || [],
      toolNames
    })
    persist()
  } catch {
    messages.value.push({
      role: 'assistant',
      content: '客服暂时无法回答，请稍后重试。'
    })
  } finally {
    loading.value = false
    await scrollToBottom()
  }
}

function onQuick(question: string): void {
  input.value = question
  onSend()
}

function resetConversation(): void {
  messages.value = []
  sessionId.value = ''
  input.value = ''
  persist()
}

function goto(path: string): void {
  visible.value = false
  router.push(path)
}
</script>

<style scoped>
.support-fab {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 2000;
  box-shadow: 0 6px 16px rgba(64, 158, 255, 0.35);
}

.fab-icon {
  margin-right: 4px;
}

.support-body {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.support-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 16px 8px;
}

.support-mode {
  color: #909399;
  font-size: 12px;
}

.support-alert {
  margin: 0 16px 8px;
}

.support-messages {
  flex: 1;
  overflow-y: auto;
  padding: 0 16px 12px;
}

.support-welcome {
  color: #606266;
  font-size: 13px;
  line-height: 1.6;
  margin-bottom: 12px;
}

.support-msg {
  margin-bottom: 12px;
  padding: 8px 10px;
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.6;
}

.support-msg.user {
  background-color: #ecf5ff;
}

.support-msg.assistant {
  background-color: #f4f4f5;
}

.support-role {
  color: #909399;
  font-size: 12px;
  margin-bottom: 2px;
}

.support-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.support-tools {
  margin-top: 6px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.support-suggestions {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.support-quick {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}

.quick-title {
  color: #909399;
  font-size: 12px;
}

.quick-item {
  justify-content: flex-start;
  margin-left: 0;
}

.support-composer {
  border-top: 1px solid #e4e7ed;
  padding: 10px 16px 12px;
}

.composer-bar {
  margin-top: 6px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.composer-hint {
  color: #909399;
  font-size: 12px;
}
</style>

<style>
.support-drawer .el-drawer__body {
  padding: 0;
  overflow: hidden;
}
</style>
