<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useTaskApi } from '@/composables/useTaskApi'
import type { ChatMessage, TaskStatus } from '@/types'

const props = defineProps<{
  taskId: string
  taskStatus?: TaskStatus | null
}>()

const { listMessages, chat, steer } = useTaskApi()
const messages = ref<ChatMessage[]>([])
const input = ref('')
const loading = ref(false)
const inserting = ref(false)

const canSteer = computed(() => {
  return !props.taskStatus || !['completed', 'error', 'cancelled'].includes(props.taskStatus)
})

async function loadMessages(id: string) {
  if (!id) {
    messages.value = []
    return
  }
  try {
    const data = await listMessages(id)
    if (props.taskId === id) {
      messages.value = data
    }
  } catch {
    if (props.taskId === id) {
      messages.value = []
    }
  }
}

onMounted(() => { loadMessages(props.taskId) })
watch(() => props.taskId, (id, prevId) => {
  if (id && id !== prevId) {
    input.value = ''
    loadMessages(id)
  }
})

async function send(insert = false) {
  if (!input.value.trim()) return
  if (insert && !canSteer.value) return
  const text = input.value.trim()
  input.value = ''
  if (insert) {
    inserting.value = true
    try {
      await steer(props.taskId, text)
      messages.value = await listMessages(props.taskId)
      ElMessage.success('已加入任务指令队列')
    } catch {
      ElMessage.error('插入任务失败')
    } finally {
      inserting.value = false
    }
    return
  }
  loading.value = true
  try {
    messages.value.push({
      message_id: `local-${Date.now()}`,
      task_id: props.taskId,
      role: 'user',
      content: text,
      source: 'chat',
      context_refs: [],
      created_at: new Date().toISOString(),
    })
    messages.value.push(await chat(props.taskId, text))
  } catch {
    ElMessage.error('Chat 调用失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="task-chat card">
    <div class="chat-head">
      <strong>Chat</strong>
      <span v-if="messages.length" class="msg-count">{{ messages.length }} 条记录</span>
    </div>

    <div v-if="messages.length" class="chat-messages">
      <div
        v-for="item in messages"
        :key="item.message_id"
        :class="['chat-message', item.role]"
      >
        <b>{{ item.role === 'user' ? '你' : 'AI 助手' }}</b>
        <p>{{ item.content }}</p>
        <small v-if="item.role === 'assistant' && item.context_refs?.some(ref => ref.startsWith('memory:'))">
          引用：{{ item.context_refs.filter(ref => ref.startsWith('memory:')).join('、') }}
        </small>
      </div>
    </div>

    <div class="chat-composer">
      <textarea
        v-model="input"
        rows="2"
        :placeholder="canSteer ? '输入提问，或插入新要求（Ctrl+Enter 发送）...' : '针对当前任务继续提问（Ctrl+Enter 发送）...'"
        @keydown.ctrl.enter="send()"
        @keydown.meta.enter="send()"
      />
      <div class="chat-actions">
        <el-button
          size="small"
          :type="canSteer ? 'default' : 'primary'"
          :loading="loading"
          :disabled="!input.trim()"
          @click="send()"
        >
          发送
        </el-button>
        <el-button
          v-if="canSteer"
          size="small"
          type="primary"
          :loading="inserting"
          :disabled="!input.trim()"
          title="将当前要求插入正在执行或等待中的任务"
          @click="send(true)"
        >
          插入当前任务
        </el-button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.task-chat {
  padding: 12px 14px;
  margin-bottom: 14px;
}

.chat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.chat-head strong {
  font-size: 13px;
  font-weight: 650;
  color: var(--text-primary);
}
.msg-count {
  font-size: 11px;
  color: var(--text-muted);
}

.chat-messages {
  max-height: 200px;
  overflow-y: auto;
  margin-bottom: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.chat-message {
  padding: 7px 10px;
  border-radius: 8px;
  background: var(--bg-primary);
}
.chat-message.user {
  background: var(--accent-subtle);
}
.chat-message b {
  font-size: 11px;
  color: var(--text-muted);
}
.chat-message p {
  margin: 2px 0 0;
  white-space: pre-wrap;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-primary);
}
.chat-message small {
  display: block;
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 10px;
}

.chat-composer {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}
textarea {
  flex: 1;
  min-height: 52px;
  max-height: 140px;
  box-sizing: border-box;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 7px 10px;
  resize: vertical;
  font-family: var(--font-sans);
  font-size: 13px;
  line-height: 1.45;
  color: var(--text-primary);
  background: var(--bg-card);
  outline: none;
  transition: border-color var(--transition-fast);
}
textarea:focus {
  border-color: var(--border-focus);
}
textarea::placeholder {
  color: var(--text-placeholder);
}

.chat-actions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex-shrink: 0;
}
.chat-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

@media (max-width: 640px) {
  .chat-composer {
    flex-direction: column;
    align-items: stretch;
  }
  .chat-actions {
    flex-direction: row;
    justify-content: flex-end;
  }
}
</style>
