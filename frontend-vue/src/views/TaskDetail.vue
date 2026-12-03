<script setup lang="ts">
import { ref, watch, onMounted, computed, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshCw, FileText, BarChart3, Braces, Pause, Play, XCircle, Trash2 } from '@lucide/vue'
import { useTaskApi } from '@/composables/useTaskApi'
import { useSSE } from '@/composables/useSSE'
import { useTaskStore } from '@/stores/task'
import type { SteerHistoryItem, TaskStatus } from '@/types'
import TaskProgress from '@/components/TaskProgress.vue'
import ReviewResult from '@/components/ReviewResult.vue'
import PrdPreview from '@/components/PrdPreview.vue'
import TechDesignPreview from '@/components/TechDesignPreview.vue'
import ClarificationPanel from '@/components/ClarificationPanel.vue'
import ApprovalPanel from '@/components/ApprovalPanel.vue'
import DeliverableView from '@/components/DeliverableView.vue'
import TaskChat from '@/components/TaskChat.vue'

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
const activeTab = ref('products')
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
async function controlTask(action: 'pause' | 'resume' | 'cancel') { try { await control(taskId.value || '', action); await queryStatus() } catch { ElMessage.error('任务控制失败') } }
async function removeCurrentTask() {
  try {
    await ElMessageBox.confirm('删除后将同时移除该任务的产物文件、消息、反馈、Steer 指令、checkpoint 和 RAG 记忆，无法恢复。', '确认删除任务', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    const result = await deleteTask(taskId.value)
    if (result.checkpoint_deleted && result.outputs_deleted && result.memories_deleted) ElMessage.success('任务及相关数据已删除')
    else ElMessage.warning('任务记录已删除，但部分关联数据清理失败，请检查后端日志')
    router.push({ name: 'history' })
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(error?.response?.data?.detail || '删除失败')
  }
}

const hasProducts = computed(() => store.statusData?.prd_doc || store.statusData?.technical_design || store.statusData?.user_manual)
const hasReview = computed(() => store.statusData?.review_result && Object.keys(store.statusData.review_result).length > 0)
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

const productEmptyText = computed(() => {
  if (store.taskStatus === 'error' || store.taskStatus === 'cancelled') {
    return '任务已终止，未生成交付产物'
  }
  if (store.taskStatus === 'paused') {
    return '任务已暂停，暂无交付产物'
  }
  return '产物生成中...'
})
</script>

<template>
  <div class="animate-in">
    <div class="page-header">
      <div>
        <h1>任务详情</h1>
        <p class="task-id-label">{{ taskId }}</p>
      </div>
      <el-button class="btn-secondary" :loading="loading" @click="queryStatus">
        <RefreshCw :size="14" style="margin-right: 5px" /> 刷新
      </el-button>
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
      <div class="task-controls">
        <el-button v-if="['running','queued'].includes(store.taskStatus || '')" @click="controlTask('pause')"><Pause :size="14" />暂停</el-button>
        <el-button v-if="store.taskStatus === 'paused'" @click="controlTask('resume')"><Play :size="14" />恢复</el-button>
        <el-button v-if="!['completed','error','cancelled'].includes(store.taskStatus || '')" type="danger" plain @click="controlTask('cancel')"><XCircle :size="14" />取消</el-button>
        <el-button v-if="!['running','queued','pausing','resuming'].includes(store.taskStatus || '')" type="danger" plain @click="removeCurrentTask"><Trash2 :size="14" />删除</el-button>
      </div>
      <TaskChat :task-id="taskId" :task-status="store.taskStatus" />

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

      <!-- Tabs -->
      <div class="tabs-bar">
        <button :class="['tab', { active: activeTab === 'products' }]" @click="activeTab = 'products'">
          <FileText :size="14" /> 交付产物
        </button>
        <button :class="['tab', { active: activeTab === 'review' }]" @click="activeTab = 'review'" :disabled="!hasReview">
          <BarChart3 :size="14" /> 评审分析
        </button>
        <button :class="['tab', { active: activeTab === 'raw' }]" @click="activeTab = 'raw'">
          <Braces :size="14" /> 原始数据
        </button>
      </div>

      <div v-if="activeTab === 'products'">
        <PrdPreview v-if="store.statusData.prd_doc" :prd="store.statusData.prd_doc" />
        <TechDesignPreview v-if="store.statusData.technical_design" :design="store.statusData.technical_design" />
        <DeliverableView v-if="store.taskStatus === 'completed'" :task-id="taskId" />
        <div v-if="!hasProducts && store.taskStatus !== 'completed'" class="empty-block">{{ productEmptyText }}</div>
      </div>

      <div v-if="activeTab === 'review'">
        <ReviewResult v-if="hasReview" :review="store.statusData.review_result!" />
        <div v-else class="empty-block">暂无评审结果</div>
      </div>

      <div v-if="activeTab === 'raw'" class="raw-block">
        <pre>{{ JSON.stringify(store.statusData, null, 2) }}</pre>
      </div>
    </div>

    <div v-else-if="!loading" class="empty-center">
      <p>输入任务 ID 查看详情</p>
    </div>
  </div>
</template>

<style scoped>
.page-header {
  display: flex; justify-content: space-between; align-items: flex-start;
  margin-bottom: 20px;
}
.page-header h1 { font-size: 22px; font-weight: 700; letter-spacing: -0.02em; margin-bottom: 2px; }
.task-id-label { font-size: 12px; color: var(--text-muted); font-family: var(--font-mono); }
.task-controls { display:flex; gap:8px; justify-content:flex-end; margin:10px 0; }
.error-panel { margin: 12px 0 16px; padding: 12px 14px; border: 1px solid #f0a0a0; background: rgba(220, 60, 60, .08); border-radius: var(--radius-sm); color: var(--text-primary); }
.error-panel strong { color: #c43d3d; font-size: 13px; }
.error-panel p { margin: 6px 0 4px; font-size: 12px; white-space: pre-wrap; word-break: break-word; }
.error-panel small { color: var(--text-muted); font-size: 11px; }
.state-notice { display:flex; flex-direction:column; gap:4px; margin: 12px 0 16px; padding: 11px 14px; border-radius: var(--radius-sm); font-size: 12px; line-height: 1.5; }
.state-notice.waiting { border: 1px solid #ead39b; background: #fffaf0; color: var(--text-secondary); }
.state-notice strong { color: #a66b00; }
.steer-history { margin: 12px 0 16px; padding: 14px; }
.steer-history-title { font-size: 13px; font-weight: 650; margin-bottom: 8px; }
.steer-history-row { display:flex; justify-content:space-between; gap: 12px; padding: 7px 0; border-top: 1px solid var(--border-light); font-size: 12px; }
.steer-history-row small { color: var(--text-muted); white-space: nowrap; }

.btn-secondary {
  background: var(--bg-card);
  border: 1px solid var(--border);
  color: var(--text-secondary);
  font-size: 12px;
  border-radius: var(--radius-sm);
  height: 32px;
}
.btn-secondary:hover { border-color: var(--text-muted); color: var(--text-primary); }

/* ── Tabs ────────────────────────────────── */
.tabs-bar {
  display: flex; gap: 0;
  border-bottom: 1px solid var(--border);
  margin-bottom: 18px;
}
.tab {
  display: flex; align-items: center; gap: 6px;
  padding: 8px 16px;
  background: none; border: none; border-bottom: 2px solid transparent;
  color: var(--text-secondary);
  font-size: 13px; font-weight: 500; font-family: var(--font-sans);
  cursor: pointer;
  transition: all var(--transition-fast);
  margin-bottom: -1px;
}
.tab:hover:not(:disabled) { color: var(--text-primary); }
.tab.active {
  color: var(--accent);
  border-bottom-color: var(--accent);
}
.tab:disabled { opacity: 0.3; cursor: not-allowed; }

.empty-block {
  padding: 40px 0; text-align: center; color: var(--text-muted); font-size: 13px;
}
.empty-center {
  padding: 80px 0; text-align: center; color: var(--text-muted);
}
.raw-block {
  background: var(--bg-primary);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 16px;
}
.raw-block pre {
  font-size: 11px;
  color: var(--text-secondary);
  white-space: pre-wrap;
  max-height: 500px;
  overflow-y: auto;
  background: transparent;
  border: none;
  padding: 0;
}
</style>
