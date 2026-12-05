<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { marked } from 'marked'
import {
  BarChart3,
  BookOpen,
  Braces,
  Check,
  Code,
  Copy,
  Download,
  FileText,
  FolderTree,
  Maximize2,
  Minimize2,
  Package,
  X,
} from '@lucide/vue'
import type { ArtifactKey, TaskStatusResponse } from '@/types'
import ReviewResult from '@/components/ReviewResult.vue'
import {
  buildCodeScaffoldMarkdown,
  buildDesignMarkdown,
  buildPRDMarkdown,
  buildUserManualMarkdown,
  downloadTextFile,
  hasCodeScaffold,
  hasUserManual,
  normalizeDirectoryStructure,
  normalizeKeyFiles,
} from '@/utils/artifacts'

const props = defineProps<{
  visible: boolean
  activeKey: ArtifactKey
  data: TaskStatusResponse
  taskId: string
}>()

const emit = defineEmits<{
  close: []
  'update:activeKey': [key: ArtifactKey]
}>()

const bodyRef = ref<HTMLElement | null>(null)
const copied = ref(false)
const copiedBlock = ref<string | null>(null)
const rawSection = ref<string>('all')
const isFullscreen = ref(false)

const scaffold = computed(() => props.data.technical_design?.code_scaffold)
const directoryTree = computed(() => normalizeDirectoryStructure(scaffold.value?.directory_structure))
const keyFiles = computed(() => normalizeKeyFiles(scaffold.value?.key_files))
const dependencies = computed(() => scaffold.value?.dependencies || [])

const hasReview = computed(() => Boolean(props.data.review_result && Object.keys(props.data.review_result).length > 0))

const navItems = computed(() => [
  { key: 'prd' as ArtifactKey, label: 'PRD 方案', icon: FileText, enabled: Boolean(props.data.prd_doc) },
  { key: 'tech' as ArtifactKey, label: '技术设计', icon: Code, enabled: Boolean(props.data.technical_design) },
  { key: 'scaffold' as ArtifactKey, label: '代码骨架', icon: FolderTree, enabled: hasCodeScaffold(scaffold.value) },
  { key: 'manual' as ArtifactKey, label: '使用说明书', icon: BookOpen, enabled: hasUserManual(props.data) },
  { key: 'review' as ArtifactKey, label: '评审分析', icon: BarChart3, enabled: hasReview.value },
  { key: 'raw' as ArtifactKey, label: '原始数据', icon: Braces, enabled: true },
])

const rawSections = computed(() => {
  const sections: Array<{ key: string; label: string; value: unknown }> = [
    { key: 'all', label: '全部', value: props.data },
  ]
  if (props.data.clarified_requirement) sections.push({ key: 'clarified', label: '需求澄清', value: props.data.clarified_requirement })
  if (props.data.prd_doc) sections.push({ key: 'prd', label: 'PRD', value: props.data.prd_doc })
  if (props.data.technical_design) sections.push({ key: 'tech', label: '技术设计', value: props.data.technical_design })
  if (hasCodeScaffold(scaffold.value)) sections.push({ key: 'scaffold', label: '代码骨架', value: scaffold.value })
  if (hasReview.value) sections.push({ key: 'review', label: '评审结果', value: props.data.review_result })
  if (props.data.metrics) sections.push({ key: 'metrics', label: '运行指标', value: props.data.metrics })
  return sections
})

const rawJsonText = computed(() => {
  const current = rawSections.value.find(s => s.key === rawSection.value) || rawSections.value[0]
  return JSON.stringify(current?.value ?? props.data, null, 2)
})

const prdMarkdown = computed(() => (props.data.prd_doc ? buildPRDMarkdown(props.data.prd_doc) : ''))
const techMarkdown = computed(() => (props.data.technical_design ? buildDesignMarkdown(props.data.technical_design) : ''))
const manualMarkdown = computed(() => (hasUserManual(props.data) ? buildUserManualMarkdown(props.data) : ''))
const scaffoldMarkdown = computed(() => (scaffold.value ? buildCodeScaffoldMarkdown(scaffold.value) : ''))

const renderedHtml = computed(() => {
  let md = ''
  if (props.activeKey === 'prd') md = prdMarkdown.value
  else if (props.activeKey === 'tech') md = techMarkdown.value
  else if (props.activeKey === 'manual') md = manualMarkdown.value
  return md ? (marked(md) as string) : ''
})

const exportPayload = computed<{ content: string; filename: string; mime: string }>(() => {
  const prefix = props.taskId || 'task'
  switch (props.activeKey) {
    case 'prd':
      return { content: prdMarkdown.value, filename: `${prefix}-prd.md`, mime: 'text/markdown;charset=utf-8' }
    case 'tech':
      return { content: techMarkdown.value, filename: `${prefix}-technical-design.md`, mime: 'text/markdown;charset=utf-8' }
    case 'scaffold':
      return { content: scaffoldMarkdown.value, filename: `${prefix}-code-scaffold.md`, mime: 'text/markdown;charset=utf-8' }
    case 'manual':
      return { content: manualMarkdown.value, filename: `${prefix}-user-manual.md`, mime: 'text/markdown;charset=utf-8' }
    case 'review':
      return {
        content: JSON.stringify(props.data.review_result || {}, null, 2),
        filename: `${prefix}-review.json`,
        mime: 'application/json;charset=utf-8',
      }
    case 'raw':
    default:
      return {
        content: rawJsonText.value,
        filename: `${prefix}-${rawSection.value === 'all' ? 'raw' : rawSection.value}.json`,
        mime: 'application/json;charset=utf-8',
      }
  }
})

function switchKey(key: ArtifactKey) {
  emit('update:activeKey', key)
}

async function copyCurrent() {
  if (!exportPayload.value.content) return
  try {
    await navigator.clipboard.writeText(exportPayload.value.content)
    copied.value = true
    setTimeout(() => { copied.value = false }, 1800)
  } catch { /* clipboard unavailable */ }
}

async function copySnippet(id: string, text: string) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copiedBlock.value = id
    setTimeout(() => {
      if (copiedBlock.value === id) copiedBlock.value = null
    }, 1800)
  } catch { /* ignore */ }
}

function downloadCurrent() {
  const { content, filename, mime } = exportPayload.value
  if (!content) return
  downloadTextFile(filename, content, mime)
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && props.visible) {
    emit('close')
  }
}

watch(
  () => props.visible,
  (isOpen) => {
    if (isOpen) {
      rawSection.value = 'all'
      isFullscreen.value = false
      document.body.style.overflow = 'hidden'
      window.addEventListener('keydown', onKeydown)
      nextTick(() => {
        if (bodyRef.value) bodyRef.value.scrollTop = 0
      })
    } else {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKeydown)
    }
  },
)

watch(
  () => props.activeKey,
  () => {
    copied.value = false
    nextTick(() => {
      if (bodyRef.value) bodyRef.value.scrollTop = 0
    })
  },
)

onUnmounted(() => {
  document.body.style.overflow = ''
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal-fade">
      <div v-if="visible" :class="['modal-backdrop', { fullscreen: isFullscreen }]" @click.self="emit('close')">
        <div :class="['modal-dialog', { fullscreen: isFullscreen }]" role="dialog" aria-modal="true">
          <!-- Sticky Header -->
          <div class="modal-header">
            <div class="modal-tabs" role="tablist">
              <button
                v-for="item in navItems"
                :key="item.key"
                :class="['modal-tab', { active: activeKey === item.key }]"
                :disabled="!item.enabled"
                @click="switchKey(item.key)"
              >
                <component :is="item.icon" :size="14" />
                <span>{{ item.label }}</span>
              </button>
            </div>

            <div class="modal-actions">
              <button
                class="action-btn"
                :disabled="!exportPayload.content"
                :title="activeKey === 'raw' || activeKey === 'review' ? '复制 JSON' : '复制 Markdown'"
                @click="copyCurrent"
              >
                <Check v-if="copied" :size="14" style="color:var(--success)" />
                <Copy v-else :size="14" />
                <span>{{ copied ? '已复制' : '复制' }}</span>
              </button>
              <button
                class="action-btn"
                :disabled="!exportPayload.content"
                title="下载文件"
                @click="downloadCurrent"
              >
                <Download :size="14" />
                <span>下载</span>
              </button>
              <button
                class="close-btn"
                :title="isFullscreen ? '还原窗口' : '全屏阅读'"
                @click="isFullscreen = !isFullscreen"
              >
                <Minimize2 v-if="isFullscreen" :size="15" />
                <Maximize2 v-else :size="15" />
              </button>
              <button class="close-btn" title="关闭 (ESC)" @click="emit('close')">
                <X :size="17" />
              </button>
            </div>
          </div>

          <!-- Scrollable Content -->
          <div ref="bodyRef" class="modal-body">
            <!-- Markdown Views: PRD / Tech Design / User Manual -->
            <template v-if="activeKey === 'prd' || activeKey === 'tech' || activeKey === 'manual'">
              <article v-if="renderedHtml" class="md-article" v-html="renderedHtml" />
              <div v-else class="modal-empty">暂无相关文档内容</div>
            </template>

            <!-- Code Scaffold View -->
            <template v-else-if="activeKey === 'scaffold'">
              <div v-if="hasCodeScaffold(scaffold)" class="scaffold-view">
                <section v-if="directoryTree" class="scaffold-section">
                  <div class="scaffold-head">
                    <h3><FolderTree :size="15" /> 目录结构</h3>
                    <button class="mini-copy" @click="copySnippet('tree', directoryTree)">
                      <Check v-if="copiedBlock === 'tree'" :size="12" style="color:var(--success)" />
                      <Copy v-else :size="12" />
                      {{ copiedBlock === 'tree' ? '已复制' : '复制' }}
                    </button>
                  </div>
                  <pre class="code-box">{{ directoryTree }}</pre>
                </section>

                <section v-if="dependencies.length" class="scaffold-section">
                  <div class="scaffold-head">
                    <h3><Package :size="15" /> 核心依赖（{{ dependencies.length }}）</h3>
                  </div>
                  <div class="dep-list">
                    <span v-for="dep in dependencies" :key="dep" class="dep-chip">{{ dep }}</span>
                  </div>
                </section>

                <section v-if="keyFiles.length" class="scaffold-section">
                  <div class="scaffold-head">
                    <h3><Code :size="15" /> 关键文件说明（{{ keyFiles.length }}）</h3>
                  </div>
                  <div class="file-list">
                    <div v-for="(file, idx) in keyFiles" :key="`${file.path}-${idx}`" class="file-card">
                      <div class="file-card-head">
                        <code class="file-path">{{ file.path }}</code>
                        <button
                          v-if="file.skeleton"
                          class="mini-copy"
                          @click="copySnippet(`file-${idx}`, file.skeleton)"
                        >
                          <Check v-if="copiedBlock === `file-${idx}`" :size="12" style="color:var(--success)" />
                          <Copy v-else :size="12" />
                          {{ copiedBlock === `file-${idx}` ? '已复制' : '复制代码' }}
                        </button>
                      </div>
                      <p v-if="file.purpose" class="file-purpose">{{ file.purpose }}</p>
                      <pre v-if="file.skeleton" class="code-box file-code">{{ file.skeleton }}</pre>
                    </div>
                  </div>
                </section>
              </div>
              <div v-else class="modal-empty">暂无代码骨架数据</div>
            </template>

            <!-- Review Analysis View -->
            <template v-else-if="activeKey === 'review'">
              <ReviewResult
                v-if="hasReview"
                :review="data.review_result!"
                :reflow-count="data.reflow_count"
                borderless
              />
              <div v-else class="modal-empty">暂无评审分析数据</div>
            </template>

            <!-- Raw Data View -->
            <template v-else-if="activeKey === 'raw'">
              <div class="raw-toolbar">
                <button
                  v-for="sec in rawSections"
                  :key="sec.key"
                  :class="['raw-pill', { active: rawSection === sec.key }]"
                  @click="rawSection = sec.key"
                >
                  {{ sec.label }}
                </button>
              </div>
              <pre class="raw-pre">{{ rawJsonText }}</pre>
            </template>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1200;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(3px);
}
.modal-backdrop.fullscreen {
  padding: 10px;
}

.modal-dialog {
  width: min(1360px, 92vw);
  height: 90vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
  transition: width 0.18s ease, height 0.18s ease;
}
.modal-dialog.fullscreen {
  width: 98vw;
  height: 96vh;
}

/* ── Header ──────────────────────────────── */
.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--border-light);
  background: var(--bg-secondary);
  flex-shrink: 0;
}

.modal-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.modal-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 11px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  font-family: var(--font-sans);
  cursor: pointer;
  transition: all var(--transition-fast);
}
.modal-tab:hover:not(:disabled) {
  background: var(--bg-overlay);
  color: var(--text-primary);
}
.modal-tab.active {
  background: var(--accent-subtle);
  border-color: #c8dcff;
  color: var(--accent);
  font-weight: 600;
}
.modal-tab:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.modal-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.action-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 30px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 7px;
  background: var(--bg-card);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  font-family: var(--font-sans);
  cursor: pointer;
  transition: all var(--transition-fast);
}
.action-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-subtle);
}
.action-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  margin-left: 4px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: all var(--transition-fast);
}
.close-btn:hover {
  background: var(--bg-overlay);
  color: var(--text-primary);
}

/* ── Body ────────────────────────────────── */
.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 28px 36px 40px;
  overscroll-behavior: contain;
}

.modal-empty {
  padding: 72px 0;
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
}

/* ── Markdown Article ────────────────────── */
.md-article {
  font-size: 14.5px;
  line-height: 1.8;
  color: var(--text-primary);
}
.md-article :deep(h1) {
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  margin: 0 0 16px;
  color: var(--text-primary);
}
.md-article :deep(h2) {
  font-size: 17px;
  font-weight: 650;
  margin: 24px 0 10px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--border-light);
  color: var(--text-primary);
}
.md-article :deep(h3) {
  font-size: 15px;
  font-weight: 650;
  margin: 16px 0 6px;
  color: var(--accent);
}
.md-article :deep(p) {
  margin-bottom: 8px;
  color: var(--text-secondary);
}
.md-article :deep(ul),
.md-article :deep(ol) {
  padding-left: 22px;
  margin-bottom: 10px;
}
.md-article :deep(li) {
  margin-bottom: 4px;
  color: var(--text-secondary);
}
.md-article :deep(strong) {
  font-weight: 600;
  color: var(--text-primary);
}
.md-article :deep(code) {
  background: var(--accent-subtle);
  color: var(--accent);
  padding: 1px 6px;
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: 0.82rem;
}
.md-article :deep(pre) {
  margin: 10px 0 14px;
  padding: 14px 16px;
  border-radius: var(--radius-md);
  background: #f5f7fb;
  border: 1px solid var(--border-light);
  overflow-x: auto;
}
.md-article :deep(pre code) {
  background: transparent;
  color: var(--text-primary);
  padding: 0;
  font-size: 12px;
  line-height: 1.6;
}
.md-article :deep(table) {
  width: 100%;
  border-collapse: collapse;
  margin: 12px 0 16px;
  font-size: 12.5px;
}
.md-article :deep(th),
.md-article :deep(td) {
  border: 1px solid var(--border);
  padding: 8px 11px;
  text-align: left;
}
.md-article :deep(th) {
  background: var(--bg-primary);
  font-weight: 600;
  color: var(--text-primary);
}
.md-article :deep(td) {
  color: var(--text-secondary);
}

/* ── Scaffold View ───────────────────────── */
.scaffold-view {
  display: flex;
  flex-direction: column;
  gap: 22px;
}
.scaffold-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.scaffold-head h3 {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 650;
  color: var(--text-primary);
}
.mini-copy {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  font-size: 11px;
  font-family: var(--font-sans);
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg-card);
  color: var(--text-secondary);
  cursor: pointer;
}
.mini-copy:hover { border-color: var(--accent); color: var(--accent); }
.code-box {
  margin: 0;
  padding: 14px 16px;
  border-radius: var(--radius-md);
  background: #f5f7fb;
  border: 1px solid var(--border-light);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.65;
  color: var(--text-primary);
  overflow-x: auto;
  white-space: pre;
}
.dep-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.dep-chip {
  font-family: var(--font-mono);
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 7px;
  background: var(--bg-primary);
  border: 1px solid var(--border-light);
  color: var(--text-secondary);
}
.file-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.file-card {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-light);
  background: var(--bg-card);
}
.file-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.file-path {
  font-family: var(--font-mono);
  font-size: 12.5px;
  font-weight: 600;
  color: var(--accent);
  background: var(--accent-subtle);
  padding: 2px 8px;
  border-radius: 5px;
}
.file-purpose {
  margin-top: 7px;
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.file-code {
  margin-top: 10px;
  max-height: 320px;
  overflow-y: auto;
}

/* ── Raw JSON View ───────────────────────── */
.raw-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
}
.raw-pill {
  padding: 4px 11px;
  font-size: 12px;
  font-weight: 500;
  font-family: var(--font-sans);
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg-card);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--transition-fast);
}
.raw-pill:hover { border-color: var(--text-muted); color: var(--text-primary); }
.raw-pill.active { background: var(--accent-subtle); border-color: var(--accent); color: var(--accent); font-weight: 600; }
.raw-pre {
  margin: 0;
  padding: 16px;
  border-radius: var(--radius-md);
  background: #f5f7fb;
  border: 1px solid var(--border-light);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-word;
}

/* ── Transition ──────────────────────────── */
.modal-fade-enter-active,
.modal-fade-leave-active {
  transition: opacity 0.16s ease;
}
.modal-fade-enter-active .modal-dialog,
.modal-fade-leave-active .modal-dialog {
  transition: transform 0.18s ease, opacity 0.16s ease;
}
.modal-fade-enter-from,
.modal-fade-leave-to {
  opacity: 0;
}
.modal-fade-enter-from .modal-dialog,
.modal-fade-leave-to .modal-dialog {
  transform: translateY(10px) scale(0.985);
  opacity: 0;
}

@media (max-width: 720px) {
  .modal-backdrop { padding: 10px; }
  .modal-dialog { width: 100%; height: 90vh; }
  .modal-header { flex-wrap: wrap; padding: 10px 12px; }
  .modal-body { padding: 16px; }
  .action-btn span { display: none; }
}
</style>
