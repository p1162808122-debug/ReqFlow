<script setup lang="ts">
import { computed } from 'vue'
import { FileInput, Brain, Lightbulb, Code, Eye, UserCheck, PackageOpen, Check, X, Pause } from '@lucide/vue'
import type { TaskStatus, TaskStatusResponse } from '@/types'

const props = defineProps<{ data: TaskStatusResponse }>()

interface Node { key: string; label: string; icon: unknown }
interface StageMeta { stepKey: string; label: string }
type StepVisualStatus = 'done' | 'active' | 'paused' | 'error' | 'cancelled' | 'pending'

const nodes: Node[] = [
  { key: 'queued',              label: '排队中',     icon: Check },
  { key: 'input_normalize',     label: '输入规范化', icon: FileInput },
  { key: 'planner',             label: '需求分析',   icon: Brain },
  { key: 'human_clarification', label: '人工澄清',   icon: Check },
  { key: 'solution',            label: '方案设计',   icon: Lightbulb },
  { key: 'engineer',            label: '工程实现',   icon: Code },
  { key: 'reviewer',            label: '智能评审',   icon: Eye },
  { key: 'human_approval',      label: '人工审批',   icon: UserCheck },
  { key: 'package_output',      label: '产物打包',   icon: PackageOpen },
]

// Map internal graph sub-nodes (evaluator/repairer/dialogue) onto the 9-step
// timeline so active progress never resets when entering an internal sub-step.
const STAGE_META: Record<string, StageMeta> = {
  queued:              { stepKey: 'queued',              label: '排队中' },
  input_normalize:     { stepKey: 'input_normalize',     label: '输入规范化' },
  planner:             { stepKey: 'planner',             label: '需求分析' },
  plan_evaluator:      { stepKey: 'planner',             label: '需求完整度评估' },
  human_clarification: { stepKey: 'human_clarification', label: '人工澄清' },
  solution:            { stepKey: 'solution',            label: '方案设计' },
  engineer:            { stepKey: 'engineer',            label: '工程实现' },
  reviewer:            { stepKey: 'reviewer',            label: '智能评审' },
  repairer:            { stepKey: 'reviewer',            label: '局部自动修复' },
  dialogue_reviewer:   { stepKey: 'reviewer',            label: '架构辩论复核' },
  dialogue_engineer:   { stepKey: 'reviewer',            label: '工程细节复核' },
  dialogue_solution:   { stepKey: 'reviewer',            label: '方案细节复核' },
  human_approval:      { stepKey: 'human_approval',      label: '人工审批' },
  package_output:      { stepKey: 'package_output',      label: '产物打包' },
}

const effectiveNodeKey = computed(() => {
  const raw = props.data.current_node || ''
  if (props.data.status === 'queued') return 'queued'
  if (props.data.status === 'waiting_human') {
    if (raw === 'human_approval' || (raw === 'reviewer' && props.data.review_result)) {
      return 'human_approval'
    }
    if (props.data.clarified_requirement) {
      return 'human_clarification'
    }
  }
  return raw
})

const currentStage = computed<StageMeta | null>(() => {
  const key = effectiveNodeKey.value
  if (!key) return null
  return STAGE_META[key] ?? { stepKey: key, label: key }
})

const currentNodeIndex = computed(() => {
  const stepKey = currentStage.value?.stepKey || effectiveNodeKey.value
  const idx = nodes.findIndex(n => n.key === stepKey)
  return idx >= 0 ? idx : -1
})

function nodeStatus(idx: number): StepVisualStatus {
  const status = props.data.status
  if (status === 'completed') return 'done'
  const cur = currentNodeIndex.value
  if (cur < 0) return 'pending'
  if (idx < cur) return 'done'
  if (idx === cur) {
    if (status === 'error') return 'error'
    if (status === 'cancelled') return 'cancelled'
    if (status === 'paused') return 'paused'
    return 'active'
  }
  return 'pending'
}

const stageSummary = computed(() => {
  const status = props.data.status
  const label = currentStage.value?.label || ''
  const reflowSuffix = props.data.reflow_count > 0 ? ` · 第 ${props.data.reflow_count} 轮返工` : ''

  switch (status) {
    case 'queued':
      return '等待后台调度执行'
    case 'running':
      return (label ? `当前阶段：${label}` : '工作流启动中') + reflowSuffix
    case 'pausing':
      return label ? `正在安全暂停（当前：${label}）` : '正在安全暂停'
    case 'resuming':
      return (label ? `恢复执行 · 当前阶段：${label}` : '恢复执行中') + reflowSuffix
    case 'waiting_human':
      if (effectiveNodeKey.value === 'human_clarification') return '当前阶段：人工澄清（等待补充需求）'
      if (effectiveNodeKey.value === 'human_approval') return '当前阶段：人工审批（等待确认交付）'
      return '等待人工处理'
    case 'paused':
      return label ? `已暂停于「${label}」` : '任务已暂停'
    case 'completed':
      return '已完成全部流程'
    case 'error':
      return label ? `终止于「${label}」` : '终止于工作流启动阶段'
    case 'cancelled':
      return label ? `停留在「${label}」` : '已取消执行'
    default:
      return label ? `当前阶段：${label}` : ''
  }
})

const STATUS_META: Record<TaskStatus, { color: string; bg: string; label: string }> = {
  queued:        { color: 'var(--info)',    bg: 'var(--info-subtle)',    label: '排队中' },
  running:       { color: 'var(--warning)', bg: 'var(--warning-subtle)', label: '执行中' },
  pausing:       { color: 'var(--warning)', bg: 'var(--warning-subtle)', label: '正在安全暂停' },
  resuming:      { color: 'var(--warning)', bg: 'var(--warning-subtle)', label: '恢复执行中' },
  waiting_human: { color: 'var(--warning)', bg: 'var(--warning-subtle)', label: '等待人工' },
  completed:     { color: 'var(--success)', bg: 'var(--success-subtle)', label: '已完成' },
  error:         { color: 'var(--danger)',  bg: 'var(--danger-subtle)',  label: '执行失败' },
  paused:        { color: 'var(--warning)', bg: 'var(--warning-subtle)', label: '已暂停' },
  cancelled:     { color: 'var(--danger)',  bg: 'var(--danger-subtle)',  label: '已取消' },
}

const statusMeta = computed(() => STATUS_META[props.data.status] || STATUS_META.queued)
</script>

<template>
  <div class="panel card">
    <div class="panel-head">
      <div class="panel-head-left">
        <span class="panel-title">工作流进度</span>
        <span v-if="stageSummary" :class="['panel-stage', data.status]">{{ stageSummary }}</span>
      </div>
      <span class="panel-badge" :style="{ color: statusMeta.color, background: statusMeta.bg }">
        {{ statusMeta.label }}
      </span>
    </div>

    <!-- Node Steps -->
    <div class="steps">
      <template v-for="(node, idx) in nodes" :key="node.key">
        <div v-if="idx > 0" :class="['step-line', nodeStatus(idx)]" />
        <div :class="['step', nodeStatus(idx)]">
          <div class="step-dot">
            <Check v-if="nodeStatus(idx) === 'done'" :size="12" />
            <X v-else-if="nodeStatus(idx) === 'error' || nodeStatus(idx) === 'cancelled'" :size="12" />
            <Pause v-else-if="nodeStatus(idx) === 'paused'" :size="12" />
            <component v-else :is="node.icon" :size="14" />
          </div>
          <span class="step-label">{{ node.label }}</span>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.panel {
  padding: 20px; margin-bottom: 18px;
}

.panel-head {
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px; flex-wrap: wrap;
  margin-bottom: 18px;
}
.panel-head-left {
  display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap;
}
.panel-title { font-size: 14px; font-weight: 600; }
.panel-stage {
  font-size: 12px; font-weight: 500; color: var(--text-secondary);
}
.panel-stage.error, .panel-stage.cancelled { color: var(--danger); }
.panel-stage.completed { color: var(--success); }
.panel-stage.waiting_human, .panel-stage.paused, .panel-stage.pausing { color: var(--warning); }

.panel-badge {
  font-size: 11px; font-weight: 600;
  padding: 2px 8px; border-radius: 4px;
  background: var(--bg-primary);
  white-space: nowrap;
}

/* ── Steps ────────────────────────────────── */
.steps {
  display: flex; align-items: center; flex-wrap: wrap;
}
.step-line {
  width: 20px; height: 1px;
  background: var(--border);
  flex-shrink: 0;
  margin: 0 2px;
}
.step-line.done, .step-line.active { background: var(--accent); }
.step-line.error { background: var(--danger); }
.step-line.paused { background: var(--warning); }
.step-line.cancelled { background: var(--border); }

.step {
  display: flex; align-items: center; gap: 6px;
  padding: 3px 0;
  transition: opacity var(--transition-fast);
}
.step.pending { opacity: 0.3; }
.step-label {
  font-size: 11px; font-weight: 500;
  color: var(--text-muted);
  white-space: nowrap;
}
.step.active .step-label { color: var(--accent); font-weight: 600; }
.step.done .step-label { color: var(--text-secondary); }
.step.error .step-label { color: var(--danger); font-weight: 600; }
.step.paused .step-label { color: var(--warning); font-weight: 600; }
.step.cancelled .step-label { color: var(--danger); font-weight: 500; }

.step-dot {
  width: 26px; height: 26px;
  border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: var(--bg-primary);
  border: 1.5px solid var(--border);
  color: var(--text-muted);
  flex-shrink: 0;
  transition: all var(--transition-base);
}
.step.done .step-dot {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}
.step.active .step-dot {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-subtle);
}
.step.paused .step-dot {
  border-color: var(--warning);
  color: var(--warning);
  background: var(--warning-subtle);
}
.step.error .step-dot {
  border-color: var(--danger);
  background: var(--danger);
  color: #fff;
}
.step.cancelled .step-dot {
  border-color: var(--danger);
  color: var(--danger);
  background: var(--danger-subtle);
}
.step.pending .step-dot {
  border-color: var(--border);
  color: var(--text-muted);
}
</style>
