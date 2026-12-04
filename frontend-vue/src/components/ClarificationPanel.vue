<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Check, HelpCircle, Pencil, Send, Sparkles } from '@lucide/vue'
import { useTaskApi } from '@/composables/useTaskApi'
import type { ClarificationQuestion, ClarifiedRequirement } from '@/types'

interface QuestionAnswer {
  selected: string[]
  otherSelected: boolean
  otherText: string
}

const props = defineProps<{ taskId: string; clarifiedRequirement: ClarifiedRequirement | null }>()
const emit = defineEmits<{ 'feedback-submitted': [] }>()
const { submitFeedback } = useTaskApi()

const answers = ref<QuestionAnswer[]>([])
const extraNote = ref('')
const submitting = ref(false)
const otherInputs = ref<Record<number, HTMLInputElement | null>>({})

const questions = computed<ClarificationQuestion[]>(() =>
  (props.clarifiedRequirement?.open_questions ?? []).map((item) => {
    const seen = new Set<string>()
    const cleanOptions: string[] = []
    for (const raw of item.options ?? []) {
      const opt = raw.trim()
      if (!opt || opt === '其他' || opt === '其它' || seen.has(opt)) continue
      seen.add(opt)
      cleanOptions.push(opt)
    }
    return {
      question: item.question,
      options: cleanOptions,
      allow_multiple: Boolean(item.allow_multiple),
      recommended_option: (item.recommended_option ?? '').trim(),
    }
  }),
)

const questionsKey = computed(() => JSON.stringify(questions.value))

watch(
  questionsKey,
  () => {
    answers.value = questions.value.map(() => ({
      selected: [],
      otherSelected: false,
      otherText: '',
    }))
    otherInputs.value = {}
  },
  { immediate: true },
)

function setOtherInputRef(idx: number, el: unknown) {
  otherInputs.value[idx] = el instanceof HTMLInputElement ? el : null
}

function isOptionSelected(idx: number, opt: string): boolean {
  return answers.value[idx]?.selected.includes(opt) ?? false
}

function isRecommended(q: ClarificationQuestion, opt: string): boolean {
  return Boolean(q.recommended_option && q.recommended_option === opt)
}

function isQuestionAnswered(idx: number): boolean {
  const ans = answers.value[idx]
  if (!ans) return false
  return ans.selected.length > 0 || (ans.otherSelected && ans.otherText.trim().length > 0)
}

const answeredCount = computed(() =>
  questions.value.reduce((count, _, idx) => count + (isQuestionAnswered(idx) ? 1 : 0), 0),
)

const hasRecommended = computed(() =>
  questions.value.some((q) => Boolean(q.recommended_option && q.options.includes(q.recommended_option))),
)

const canSubmit = computed(() => answeredCount.value > 0 || extraNote.value.trim().length > 0)

function toggleOption(idx: number, opt: string) {
  const q = questions.value[idx]
  const ans = answers.value[idx]
  if (!q || !ans) return

  if (q.allow_multiple) {
    const pos = ans.selected.indexOf(opt)
    if (pos >= 0) {
      ans.selected.splice(pos, 1)
    } else {
      ans.selected.push(opt)
    }
    return
  }

  if (ans.selected.length === 1 && ans.selected[0] === opt && !ans.otherSelected) {
    ans.selected = []
  } else {
    ans.selected = [opt]
    ans.otherSelected = false
  }
}

async function toggleOther(idx: number) {
  const q = questions.value[idx]
  const ans = answers.value[idx]
  if (!q || !ans) return

  ans.otherSelected = !ans.otherSelected
  if (ans.otherSelected) {
    if (!q.allow_multiple) {
      ans.selected = []
    }
    await nextTick()
    otherInputs.value[idx]?.focus()
  }
}

function applyRecommended() {
  questions.value.forEach((q, idx) => {
    const ans = answers.value[idx]
    if (!ans || !q.recommended_option || !q.options.includes(q.recommended_option)) return
    ans.selected = [q.recommended_option]
    ans.otherSelected = false
  })
}

function buildFeedbackText(): string {
  const note = extraNote.value.trim()
  if (questions.value.length === 0) {
    return note
  }

  const lines = questions.value.map((q, idx) => {
    const ans = answers.value[idx]
    const parts: string[] = [...(ans?.selected ?? [])]
    const custom = ans?.otherSelected ? ans.otherText.trim() : ''
    if (custom) {
      parts.push(`其他：${custom}`)
    }
    const answerText = parts.length > 0 ? parts.join('、') : '（未指定，按默认假设推进）'
    return `${idx + 1}. ${q.question}\n   答：${answerText}`
  })

  if (note) {
    lines.push('', `补充说明：${note}`)
  }
  return lines.join('\n')
}

async function handleSubmit() {
  if (!canSubmit.value) return
  const feedback = buildFeedbackText()
  if (!feedback.trim()) return

  submitting.value = true
  try {
    await submitFeedback(props.taskId, { feedback })
    ElMessage.success('反馈已提交')
    extraNote.value = ''
    emit('feedback-submitted')
  } catch {
    ElMessage.error('提交失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="panel card">
    <div class="panel-head">
      <div class="head-left">
        <HelpCircle :size="16" style="color: var(--warning)" />
        <span class="head-title">需求澄清</span>
        <span v-if="questions.length" class="progress-badge">
          已选 {{ answeredCount }} / {{ questions.length }} 题
        </span>
      </div>
      <button
        v-if="hasRecommended"
        type="button"
        class="btn-recommend"
        :disabled="submitting"
        @click="applyRecommended"
      >
        <Sparkles :size="13" />
        <span>一键采用推荐</span>
      </button>
    </div>

    <div v-if="questions.length" class="question-list">
      <div
        v-for="(q, idx) in questions"
        :key="idx"
        :class="['q-card', { answered: isQuestionAnswered(idx) }]"
      >
        <div class="q-header">
          <div class="q-title">{{ idx + 1 }}. {{ q.question }}</div>
          <span :class="['mode-tag', q.allow_multiple ? 'multi' : 'single']">
            {{ q.allow_multiple ? '可多选' : '单选' }}
          </span>
        </div>

        <div class="options-wrap">
          <button
            v-for="opt in q.options"
            :key="opt"
            type="button"
            :class="['opt-chip', { selected: isOptionSelected(idx, opt) }]"
            :disabled="submitting"
            @click="toggleOption(idx, opt)"
          >
            <Check v-if="isOptionSelected(idx, opt)" :size="13" class="opt-icon" />
            <span>{{ opt }}</span>
            <span v-if="isRecommended(q, opt)" class="rec-tag">推荐</span>
          </button>

          <button
            type="button"
            :class="['opt-chip other-chip', { selected: answers[idx]?.otherSelected }]"
            :disabled="submitting"
            @click="toggleOther(idx)"
          >
            <Pencil :size="12" class="opt-icon" />
            <span>其他</span>
          </button>
        </div>

        <div v-if="answers[idx]?.otherSelected" class="other-input-wrap">
          <input
            :ref="(el) => setOtherInputRef(idx, el)"
            v-model="answers[idx].otherText"
            type="text"
            class="other-input"
            placeholder="请输入自定义回答..."
            :disabled="submitting"
          />
        </div>
      </div>
    </div>

    <div class="footer-row">
      <textarea
        v-model="extraNote"
        class="text-input"
        :placeholder="questions.length ? '额外补充说明（可选）...' : '请补充需求信息...'"
        rows="2"
        :disabled="submitting"
      ></textarea>
      <el-button class="btn-submit" :loading="submitting" :disabled="!canSubmit" @click="handleSubmit">
        <Send :size="13" style="margin-right: 4px" /> 提交并继续
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.panel {
  padding: 16px;
  margin-bottom: 16px;
  border-left: 3px solid var(--warning);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.head-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.head-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.progress-badge {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-secondary);
  background: var(--bg-primary);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 2px 8px;
}

.btn-recommend {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 500;
  color: var(--accent);
  background: var(--accent-subtle);
  border: 1px solid rgba(36, 107, 253, 0.22);
  border-radius: var(--radius-sm);
  padding: 5px 10px;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast);
}
.btn-recommend:hover:not(:disabled) {
  background: #dfeaff;
  border-color: var(--accent);
}
.btn-recommend:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.question-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 12px;
}

.q-card {
  background: var(--bg-primary);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 12px 14px;
  transition: border-color var(--transition-fast), background var(--transition-fast);
}
.q-card.answered {
  border-color: rgba(36, 107, 253, 0.35);
  background: #fafcff;
}

.q-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.q-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  line-height: 1.5;
}

.mode-tag {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 500;
  padding: 1px 7px;
  border-radius: 999px;
  line-height: 1.6;
}
.mode-tag.single {
  color: var(--text-muted);
  background: var(--bg-card);
  border: 1px solid var(--border);
}
.mode-tag.multi {
  color: var(--accent);
  background: var(--accent-subtle);
  border: 1px solid rgba(36, 107, 253, 0.2);
}

.options-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.opt-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  font-size: 12px;
  line-height: 1.4;
  color: var(--text-primary);
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition-fast);
}
.opt-chip:hover:not(:disabled) {
  border-color: var(--accent-hover);
  color: var(--accent);
  background: var(--bg-card-hover);
}
.opt-chip.selected {
  color: var(--accent);
  background: var(--accent-subtle);
  border-color: var(--accent);
  font-weight: 500;
}
.opt-chip.other-chip {
  border-style: dashed;
  color: var(--text-secondary);
}
.opt-chip.other-chip.selected {
  border-style: solid;
  color: var(--accent);
}
.opt-chip:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.opt-icon {
  flex-shrink: 0;
}

.rec-tag {
  font-size: 10px;
  font-weight: 600;
  color: var(--warning);
  background: var(--warning-subtle);
  border-radius: 4px;
  padding: 1px 5px;
  margin-left: 2px;
}

.other-input-wrap {
  margin-top: 8px;
}

.other-input {
  width: 100%;
  background: var(--bg-card);
  border: 1px solid var(--accent);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 12px;
  padding: 7px 10px;
  border-radius: var(--radius-sm);
  outline: none;
  box-shadow: 0 0 0 2px var(--accent-glow);
}
.other-input::placeholder {
  color: var(--text-placeholder);
}

.footer-row {
  display: flex;
  gap: 8px;
  align-items: flex-end;
}

.text-input {
  flex: 1;
  background: var(--bg-primary);
  border: 1px solid var(--border);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 12px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  outline: none;
  resize: vertical;
}
.text-input:focus {
  border-color: var(--accent);
}
.text-input::placeholder {
  color: var(--text-placeholder);
}

.btn-submit {
  height: 36px;
  font-weight: 600;
  font-size: 12px;
  border-radius: var(--radius-sm);
  background: var(--accent-dark);
  border: none;
  color: #fff;
  white-space: nowrap;
}
.btn-submit:hover {
  background: var(--accent);
}
</style>
