<template>
  <el-dialog
    :model-value="visible"
    title="上线准入检查"
    width="900px"
    top="6vh"
    @update:model-value="onVisibleChange"
  >
    <el-form label-width="120px" size="small">
      <el-form-item label="策略">
        <el-input v-model="form.strategy_name" placeholder="策略名称" />
      </el-form-item>
      <el-form-item label="基准回测 run_id">
        <el-input v-model="form.backtest_run_id" placeholder="成功完成的回测记录 run_id" />
      </el-form-item>
      <el-form-item label="候选运行实例">
        <el-select
          v-if="candidateOptions.length"
          v-model="form.candidate_run_id"
          placeholder="请选择运行实例"
          style="width: 100%"
        >
          <el-option
            v-for="item in candidateOptions"
            :key="item.run_id"
            :label="`${item.run_id} (${item.strategy_name} · ${item.status})`"
            :value="item.run_id"
          />
        </el-select>
        <el-input v-else v-model="form.candidate_run_id" placeholder="策略运行实例 run_id" />
      </el-form-item>
      <el-form-item label="准入目标">
        <el-radio-group v-model="form.target">
          <el-radio-button label="paper">模拟盘</el-radio-button>
          <el-radio-button label="live">实盘</el-radio-button>
        </el-radio-group>
        <el-input
          v-if="form.target === 'live'"
          v-model="form.gateway_name"
          placeholder="实盘网关名称，如 CTP"
          style="width: 220px; margin-left: 12px"
        />
      </el-form-item>
    </el-form>

    <div class="check-actions">
      <el-button type="primary" size="small" :loading="checking" @click="onEvaluate">
        执行检查
      </el-button>
      <span v-if="evaluation" class="check-summary">
        检查时间：{{ evaluation.checked_at }} ·
        通过 {{ passCount }} · 警告 {{ evaluation.warn_count }} · 失败 {{ evaluation.fail_count }} ·
        指纹 {{ evaluation.fingerprint.slice(0, 12) }}…
      </span>
    </div>

    <el-table
      v-if="evaluation"
      :data="evaluation.checks"
      size="small"
      border
      stripe
      max-height="320"
    >
      <el-table-column prop="title" label="检查项" width="160" />
      <el-table-column label="结果" width="80">
        <template #default="{ row }">
          <el-tag :type="checkType(row.status)" size="small">{{ row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="message" label="说明" min-width="220" />
      <el-table-column label="证据" min-width="200">
        <template #default="{ row }">
          <span class="evidence-text">{{ evidenceText(row.evidence) }}</span>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="evaluation" class="record-section">
      <el-form label-width="120px" size="small">
        <el-form-item label="上线决定">
          <el-radio-group v-model="decision">
            <el-radio-button label="promote">同意上线</el-radio-button>
            <el-radio-button label="defer">暂缓上线</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="note" type="textarea" :rows="2" placeholder="验收结论与说明" />
        </el-form-item>
        <el-form-item v-if="needsOverride" label="管理员豁免">
          <el-checkbox v-model="override" :disabled="!isAdmin">
            豁免未通过的检查项
          </el-checkbox>
          <span v-if="!isAdmin" class="field-hint">只有管理员可以豁免未通过项</span>
          <el-input
            v-if="override"
            v-model="overrideReason"
            placeholder="必须填写豁免原因"
            style="margin-top: 8px"
          />
        </el-form-item>
      </el-form>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :disabled="!evaluation"
        :loading="saving"
        @click="onSave"
      >
        保存验收记录
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { usePromotionStore } from '@/stores/promotion'
import type { PromotionRecord } from '@/api/types'

interface CandidateOption {
  run_id: string
  strategy_name: string
  status: string
}

const props = withDefaults(defineProps<{
  modelValue: boolean
  backtestRunId?: string
  strategyName?: string
  candidateRunId?: string
  candidateOptions?: CandidateOption[]
}>(), {
  backtestRunId: '',
  strategyName: '',
  candidateRunId: '',
  candidateOptions: () => []
})

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'saved', record: PromotionRecord): void
}>()

const auth = useAuthStore()
const store = usePromotionStore()

const checking = ref(false)
const saving = ref(false)
const evaluation = ref<any>(null)
const decision = ref('promote')
const note = ref('')
const override = ref(false)
const overrideReason = ref('')

const form = ref({
  strategy_name: '',
  backtest_run_id: '',
  candidate_run_id: '',
  target: 'paper',
  gateway_name: ''
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const isAdmin = computed<boolean>(() => auth.profile?.role === 'admin')
const passCount = computed<number>(() => {
  if (!evaluation.value) {
    return 0
  }
  return evaluation.value.checks.filter((item: any) => item.status === 'pass').length
})
const needsOverride = computed<boolean>(() => {
  return decision.value === 'promote'
    && Boolean(evaluation.value)
    && evaluation.value.fail_count > 0
})

function initForm(): void {
  form.value = {
    strategy_name: props.strategyName || '',
    backtest_run_id: props.backtestRunId || '',
    candidate_run_id: props.candidateRunId || '',
    target: 'paper',
    gateway_name: ''
  }
  evaluation.value = null
  decision.value = 'promote'
  note.value = ''
  override.value = false
  overrideReason.value = ''
}

watch(() => props.modelValue, value => {
  if (value) {
    initForm()
  }
})

function onVisibleChange(value: boolean): void {
  visible.value = value
}

function checkType(status: string): string {
  if (status === 'fail') {
    return 'danger'
  }
  if (status === 'warn') {
    return 'warning'
  }
  return 'success'
}

function evidenceText(evidence: Record<string, any> | undefined): string {
  if (!evidence || !Object.keys(evidence).length) {
    return '-'
  }
  const text: string = JSON.stringify(evidence)
  return text.length > 160 ? `${text.slice(0, 160)}…` : text
}

async function onEvaluate(): Promise<void> {
  if (!form.value.backtest_run_id) {
    ElMessage.warning('请填写基准回测 run_id')
    return
  }
  if (!form.value.candidate_run_id) {
    ElMessage.warning('请选择候选运行实例')
    return
  }

  checking.value = true
  try {
    evaluation.value = await store.evaluate({
      strategy_name: form.value.strategy_name,
      backtest_run_id: form.value.backtest_run_id,
      candidate_run_id: form.value.candidate_run_id,
      target: form.value.target,
      gateway_name: form.value.gateway_name
    })
  } finally {
    checking.value = false
  }
}

async function onSave(): Promise<void> {
  if (!evaluation.value) {
    return
  }

  saving.value = true
  try {
    const record: PromotionRecord = await store.createRecord({
      strategy_name: form.value.strategy_name,
      backtest_run_id: form.value.backtest_run_id,
      candidate_run_id: form.value.candidate_run_id,
      target: form.value.target,
      gateway_name: form.value.gateway_name,
      decision: decision.value,
      note: note.value,
      fingerprint: evaluation.value.fingerprint,
      override: override.value,
      override_reason: overrideReason.value
    })
    ElMessage.success('验收记录已保存')
    visible.value = false
    emit('saved', record)
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.check-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 8px 0 12px;
}

.check-summary {
  color: #909399;
  font-size: 12px;
}

.evidence-text {
  color: #606266;
  font-size: 12px;
  word-break: break-all;
}

.record-section {
  margin-top: 14px;
}

.field-hint {
  margin-left: 10px;
  color: #909399;
  font-size: 12px;
}
</style>
