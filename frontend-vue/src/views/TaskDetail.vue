<script setup lang="ts">
import { ref, watch, onMounted, computed, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  RefreshCw,
  FileText,
  Code,
  FolderTree,
  BookOpen,
  BarChart3,
  Braces,
  Pause,
  Play,
  XCircle,
  Trash2,
} from '@lucide/vue'
import { useTaskApi } from '@/composables/useTaskApi'
import { useSSE } from '@/composables/useSSE'
import { useTaskStore } from '@/stores/task'
import type { ArtifactKey, SteerHistoryItem, TaskStatus } from '@/types'
import { hasCodeScaffold, hasUserManual } from '@/utils/artifacts'
import TaskProgress from '@/components/TaskProgress.vue'
import ClarificationPanel from '@/components/ClarificationPanel.vue'
import ApprovalPanel from '@/components/ApprovalPanel.vue'
import TaskChat from '@/components/TaskChat.vue'
import ArtifactModal from '@/components/ArtifactModal.vue'

const route = useRoute()
const router = useRouter()
const { getTaskStatus, control, deleteTask } = useTaskApi()
const store = useTaskStore()

const ACTIVE_SSE_STATUSES = new Set<TaskStatus>(['running', 'pausing', 'resuming'])
const TERMINAL_STATUSES = new Set<TaskStatus>(['completed', 'error', 'cancelled'])

function isActiveSSEStatus(status: TaskStatus | null | undefined): boolean {
  return Boolean(status && ACTIVE_SSE_STATUSES.has(status))
}

function isTerminalStatus(status: TaskStatus | null | undefined): boolean {
  return Boolean(status && TERMINAL_STATUSES.has(status))
}

const taskId = computed(() => (route.params.id as string) || store.taskId || '')
const loading = ref(false)
const modalOpen = ref(false)
const activeArtifact = ref<ArtifactKey>('prd')
let pollTimer: ReturnType<typeof setInterval> | null = null
let activeQueries = 0
let latestQuerySeq = 0

const { lastEvent, connect: connectSSE, disconnect: disconnectSSE } = useSSE(taskId)

onMounted(() => {
  if (taskId.value) {
    store.setTaskId(taskId.value)
    queryStatus()
    pollTimer = setInterval(() => {
      if (!isTerminalStatus(store.taskStatus) && !loading.value) queryStatus()
    }, 2500)
  }
})
onUnmounted(() => { disconnectSSE(); if (pollTimer) clearInterval(pollTimer) })

watch(lastEvent, (event) => {
  if (!event || isTerminalStatus(store.taskStatus)) return
  if (event.type === 'node_end' || event.type === 'done' || event.type === 'interrupt' || event.type === 'error') {
    if (event.type === 'done' || event.type === 'error') {
      disconnectSSE()
    }
    queryStatus()
  }
})

watch(() => route.params.id, (id, prevId) => {
  if (id && typeof id === 'string' && id !== prevId) {
    modalOpen.value = false
    disconnectSSE()
    lastEvent.value = null
    store.setTaskId(id)
    queryStatus()
  }
})

async function queryStatus() {
  const id = taskId.value
  if (!id) return
  const seq = ++latestQuerySeq
  activeQueries += 1
  loading.value = true
  try {
    const data = await getTaskStatus(id)
    if (id !== taskId.value || seq !== latestQuerySeq) return
    store.setStatusData(data)
    if (isActiveSSEStatus(data.status)) {
      connectSSE()
    } else {
      disconnectSSE()
    }
  } catch {
    if (id === taskId.value && seq === latestQuerySeq) {
      ElMessage.error('查询失败')
    }
  } finally {
    activeQueries = Math.max(0, activeQueries - 1)
    loading.value = activeQueries > 0
  }
}

function onFeedbackSubmitted() { queryStatus() }

async function controlTask(action: 'pause' | 'resume' | 'cancel') {
  try {
    await control(taskId.value || '', action)
    await queryStatus()
  } catch {
    ElMessage.error('任务控制失败')
  }
}

async function removeCurrentTask() {
  try {
    await ElMessageBox.confirm(
      '删除后将同时移除该任务的产物文件、消息、反馈、Steer 指令、checkpoint 和 RAG 记忆，无法恢复。',
      '确认删除任务',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
    const result = await deleteTask(taskId.value)
    if (result.checkpoint_deleted && result.outputs_deleted && result.memories_deleted) {
      ElMessage.success('任务及相关数据已删除')
    } else {
      ElMessage.warning('任务记录已删除，但部分关联数据清理失败，请检查后端日志')
    }
    router.push({ name: 'history' })
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') {
      ElMessage.error(error?.response?.data?.detail || '删除失败')
    }
  }
}

const hasReview = computed(() =>
  Boolean(store.statusData?.review_result && Object.keys(store.statusData.review_result).length > 0),
)
const hasProducts = computed(() =>
  Boolean(store.statusData?.prd_doc || store.statusData?.technical_design || store.statusData?.user_manual),
)
const needsClarification = computed(() =>
  store.taskStatus === 'waiting_human' &&
  store.statusData?.current_node !== 'reviewer' &&
  !!store.statusData?.clarified_requirement,
)
const needsApproval = computed(() =>
  store.taskStatus === 'waiting_human' &&
  store.statusData?.current_node === 'reviewer' &&
  !!store.statusData?.review_result,
)

const artifactButtons = computed(() => {
  const data = store.statusData
  const review = data?.review_result
  const reviewBadge = hasReview.value && review
    ? { text: Number(review.overall_score ?? 0).toFixed(1), pass: Boolean(review.passed) }
    : null

  return [
    {
      key: 'prd' as ArtifactKey,
      label: 'PRD 方案',
      icon: FileText,
      enabled: Boolean(data?.prd_doc),
      badge: null,
    },
    {
      key: 'tech' as ArtifactKey,
      label: '技术设计',
      icon: Code,
      enabled: Boolean(data?.technical_design),
      badge: null,
    },
    {
      key: 'scaffold' as ArtifactKey,
      label: '代码骨架',
      icon: FolderTree,
      enabled: hasCodeScaffold(data?.technical_design?.code_scaffold),
      badge: null,
    },
    {
      key: 'manual' as ArtifactKey,
      label: '使用说明书',
      icon: BookOpen,
      enabled: hasUserManual(data),
      badge: null,
    },
    {
      key: 'review' as ArtifactKey,
      label: '评审分析',
      icon: BarChart3,
      enabled: hasReview.value,
      badge: reviewBadge,
    },
    {
      key: 'raw' as ArtifactKey,
      label: '原始数据',
      icon: Braces,
      enabled: Boolean(data),
      badge: null,
    },
  ]
})

function openArtifact(key: ArtifactKey) {
  activeArtifact.value = key
  modalOpen.value = true
}

function formatSteerStatus(item: SteerHistoryItem): string {
  if (item.artifact_changed === true) {
    return `产物已变化：${(item.changed_areas || []).join('、')}`
  }
  if (item.artifact_changed === false) {
    return '未检测到产物变化'
  }
  if (store.taskStatus === 'error' || store.taskStatus === 'cancelled') {
    return '任务已终止，未完成产物验证'
  }
  if (store.taskStatus === 'completed') {
    return '已完成，未记录产物变更'
  }
  return '已应用，等待产物验证'
}

const artifactHint = computed(() => {
  if (hasProducts.value || hasReview.value) return '点击上方按钮弹窗查看完整文档与细节'
  if (store.taskStatus === 'error' || store.taskStatus === 'cancelled') {
    return '任务已终止，未生成交付产物'
  }
  if (store.taskStatus === 'paused') {
    return '任务已暂停，暂无交付产物'
  }
  return '产物生成中，完成后对应按钮将自动亮起...'
})
</script>

<template>
  <div class="animate-in">
    <div class="page-header">
      <div>
        <h1>任务详情</h1>
        <p class="task-id-label">{{ taskId }}</p>
      </div>
      <div class="header-actions">
        <el-button
          v-if="['running', 'queued'].includes(store.taskStatus || '')"
          size="small"
          @click="controlTask('pause')"
        >
          <Pause :size="13" style="margin-right: 4px" /> 暂停
        </el-button>
        <el-button
          v-if="store.taskStatus === 'paused'"
          size="small"
          @click="controlTask('resume')"
        >
          <Play :size="13" style="margin-right: 4px" /> 恢复
        </el-button>
        <el-button
          v-if="store.statusData && !['completed', 'error', 'cancelled'].includes(store.taskStatus || '')"
          size="small"
          type="danger"
          plain
          @click="controlTask('cancel')"
        >
          <XCircle :size="13" style="margin-right: 4px" /> 取消
        </el-button>
        <el-button
          v-if="store.statusData && !['running', 'queued', 'pausing', 'resuming'].includes(store.taskStatus || '')"
          size="small"
          type="danger"
          plain
          @click="removeCurrentTask"
        >
          <Trash2 :size="13" style="margin-right: 4px" /> 删除
        </el-button>
        <el-button class="btn-secondary" :loading="loading" @click="queryStatus">
          <RefreshCw :size="13" style="margin-right: 5px" /> 刷新
        </el-button>
      </div>
    </div>

    <div v-if="store.statusData">
      <TaskProgress :data="store.statusData" />

      <div v-if="store.taskStatus === 'waiting_human'" class="state-notice waiting">
        <strong>任务等待人工处理</strong>
        <span v-if="store.statusData.current_node === 'human_clarification'">请补充需求澄清信息，提交后会从需求分析节点继续。</span>
        <span v-else-if="store.statusData.current_node === 'reviewer'">请处理评审结果。未通过的评审不能直接批准交付。</span>
      </div>

      <div v-if="store.statusData.steer_history?.length" class="steer-history card">
        <div class="steer-history-title">已应用的任务插入</div>
        <div v-for="item in store.statusData.steer_history" :key="String(item.instruction_id)" class="steer-history-row">
          <span>{{ item.content }}</span>
          <small>{{ item.target_node }} → {{ item.reentered_node }} · {{ formatSteerStatus(item) }}</small>
        </div>
      </div>

      <div v-if="store.taskStatus === 'error' && store.statusData.error_message" class="error-panel">
        <strong>执行失败原因</strong>
        <p>{{ store.statusData.error_message }}</p>
        <small>失败节点：{{ store.statusData.current_node || '工作流启动阶段' }}</small>
      </div>

      <ClarificationPanel
        v-if="needsClarification"
        :task-id="taskId"
        :clarified-requirement="store.statusData.clarified_requirement"
        @feedback-submitted="onFeedbackSubmitted"
      />

      <ApprovalPanel
        v-if="needsApproval"
        :task-id="taskId"
        :review="store.statusData.review_result"
        @feedback-submitted="onFeedbackSubmitted"
      />

      <TaskChat :task-id="taskId" :task-status="store.taskStatus" />

      <!-- Compact Single-Row Artifact Buttons -->
      <section class="artifacts-bar card">
        <div class="artifacts-row">
          <button
            v-for="item in artifactButtons"
            :key="item.key"
            class="artifact-btn"
            :disabled="!item.enabled"
            :title="item.enabled ? `查看${item.label}` : `${item.label}暂未生成`"
            @click="openArtifact(item.key)"
          >
            <component :is="item.icon" :size="14" class="artifact-icon" />
            <span>{{ item.label }}</span>
            <span
              v-if="item.badge"
              :class="['score-pill', item.badge.pass ? 'pass' : 'fail']"
            >
              {{ item.badge.text }}
            </span>
          </button>
        </div>
        <p class="artifacts-hint">{{ artifactHint }}</p>
      </section>

      <ArtifactModal
        :visible="modalOpen"
        :active-key="activeArtifact"
        :data="store.statusData"
        :task-id="taskId"
        @close="modalOpen = false"
        @update:active-key="activeArtifact = $event"
      />
    </div>

    <div v-else-if="!loading" class="empty-center">
      <p>输入任务 ID 查看详情</p>
    </div>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}
.page-header h1 { font-size: 22px; font-weight: 700; letter-spacing: -0.02em; margin-bottom: 2px; }
.task-id-label { font-size: 12px; color: var(--text-muted); font-family: var(--font-mono); }
.header-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.header-actions :deep(.el-button + .el-button) { margin-left: 0; }

.error-panel { margin: 12px 0 14px; padding: 12px 14px; border: 1px solid #f0a0a0; background: rgba(220, 60, 60, .08); border-radius: var(--radius-sm); color: var(--text-primary); }
.error-panel strong { color: #c43d3d; font-size: 13px; }
.error-panel p { margin: 6px 0 4px; font-size: 12px; white-space: pre-wrap; word-break: break-word; }
.error-panel small { color: var(--text-muted); font-size: 11px; }

.state-notice { display: flex; flex-direction: column; gap: 4px; margin: 12px 0 14px; padding: 11px 14px; border-radius: var(--radius-sm); font-size: 12px; line-height: 1.5; }
.state-notice.waiting { border: 1px solid #ead39b; background: #fffaf0; color: var(--text-secondary); }
.state-notice strong { color: #a66b00; }

.steer-history { margin: 12px 0 14px; padding: 12px 14px; }
.steer-history-title { font-size: 13px; font-weight: 650; margin-bottom: 8px; }
.steer-history-row { display: flex; justify-content: space-between; gap: 12px; padding: 6px 0; border-top: 1px solid var(--border-light); font-size: 12px; }
.steer-history-row small { color: var(--text-muted); white-space: nowrap; }

.btn-secondary {
  background: var(--bg-card);
  border: 1px solid var(--border);
  color: var(--text-secondary);
  font-size: 12px;
  border-radius: var(--radius-sm);
  height: 30px;
}
.btn-secondary:hover { border-color: var(--text-muted); color: var(--text-primary); }

/* ── Artifact Bar ────────────────────────── */
.artifacts-bar {
  padding: 14px 16px;
}
.artifacts-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.artifact-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 13px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--bg-card);
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 550;
  font-family: var(--font-sans);
  cursor: pointer;
  transition: all var(--transition-fast);
}
.artifact-btn .artifact-icon {
  color: var(--accent);
  flex-shrink: 0;
}
.artifact-btn:hover:not(:disabled) {
  border-color: var(--accent);
  background: var(--accent-subtle);
  color: var(--accent);
  transform: translateY(-1px);
}
.artifact-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
  background: var(--bg-primary);
  color: var(--text-muted);
}
.artifact-btn:disabled .artifact-icon {
  color: var(--text-muted);
}

.score-pill {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  line-height: 1.3;
}
.score-pill.pass {
  background: var(--success-subtle);
  color: var(--success);
}
.score-pill.fail {
  background: var(--danger-subtle);
  color: var(--danger);
}

.artifacts-hint {
  margin-top: 9px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.empty-center {
  padding: 80px 0;
  text-align: center;
  color: var(--text-muted);
}
</style>
