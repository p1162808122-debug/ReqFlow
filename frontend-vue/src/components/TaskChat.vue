<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useTaskApi } from '@/composables/useTaskApi'
import type { ChatMessage } from '@/types'

const props = defineProps<{ taskId: string }>()
const { listMessages, chat, steer } = useTaskApi()
const messages = ref<ChatMessage[]>([])
const input = ref('')
const loading = ref(false)
const inserting = ref(false)
onMounted(async () => { messages.value = await listMessages(props.taskId) })
async function send(insert = false) {
  if (!input.value.trim()) return
  const text = input.value.trim(); input.value = ''
  if (insert) { inserting.value = true; try { await steer(props.taskId, text); messages.value = await listMessages(props.taskId); ElMessage.success('已加入任务指令队列') } catch { ElMessage.error('插入任务失败') } finally { inserting.value = false }; return }
  loading.value = true
  try { messages.value.push({ message_id: `local-${Date.now()}`, task_id: props.taskId, role: 'user', content: text, source: 'chat', context_refs: [], created_at: new Date().toISOString() }); messages.value.push(await chat(props.taskId, text)) } catch { ElMessage.error('Chat 调用失败') } finally { loading.value = false }
}
</script>
<template>
  <section class="task-chat card">
    <div class="chat-title"><strong>任务 Chat</strong><span>沿用当前任务模型</span></div>
    <div class="chat-messages"><div v-for="item in messages" :key="item.message_id" :class="['chat-message', item.role]"><b>{{ item.role === 'user' ? '你' : 'DeepSeek' }}</b><p>{{ item.content }}</p><small v-if="item.role === 'assistant' && item.context_refs?.some(ref => ref.startsWith('memory:'))">引用：{{ item.context_refs.filter(ref => ref.startsWith('memory:')).join('、') }}</small></div><div v-if="!messages.length" class="chat-empty">询问当前 PRD、技术设计或评审结果</div></div>
    <textarea v-model="input" rows="3" placeholder="继续追问，或输入要插入任务的新要求..." @keydown.ctrl.enter="send()" />
    <div class="chat-actions"><el-button :loading="loading" :disabled="!input.trim()" @click="send()">发送</el-button><el-button :loading="inserting" :disabled="!input.trim()" type="primary" @click="send(true)">插入当前任务</el-button></div>
  </section>
</template>
<style scoped>
.task-chat { padding: 18px; margin-top: 18px; }
.chat-title { display:flex; justify-content:space-between; margin-bottom:12px; font-size:14px; }.chat-title span { color:var(--text-muted); font-size:11px; }
.chat-messages { max-height:300px; overflow:auto; padding:4px 0; }.chat-message { padding:9px 11px; margin:6px 0; border-radius:8px; background:var(--bg-primary); }.chat-message.user { background:var(--accent-subtle); }.chat-message b { font-size:11px; color:var(--text-muted); }.chat-message p { margin:4px 0 0; white-space:pre-wrap; font-size:13px; line-height:1.55; }.chat-empty { color:var(--text-muted); font-size:12px; padding:24px 0; text-align:center; }
.chat-message small { display:block; margin-top:6px; color:var(--text-muted); font-size:10px; }
textarea { width:100%; box-sizing:border-box; border:1px solid var(--border); border-radius:8px; padding:10px; resize:vertical; font:inherit; margin-top:10px; }.chat-actions { display:flex; justify-content:flex-end; gap:8px; margin-top:8px; }
</style>
