<script setup lang="ts">
import { computed, ref } from 'vue'
import { ShieldCheck, ShieldX, AlertTriangle, Lightbulb } from '@lucide/vue'
import type { ReviewResult as ReviewType } from '@/types'

const props = defineProps<{
  review: ReviewType
  reflowCount?: number
  borderless?: boolean
}>()

const targetFilter = ref<'all' | 'solution' | 'engineer'>('all')

function colorForScore(score: number): string {
  if (score >= 8) return 'var(--success)'
  if (score >= 6) return 'var(--warning)'
  return 'var(--danger)'
}

function pctForScore(score: number): string {
  const clamped = Math.max(0, Math.min(10, score || 0))
  return `${clamped * 10}%`
}

const severityMeta: Record<string, { label: string; cls: string }> = {
  critical: { label: '致命', cls: 'sev-critical' },
  high: { label: '高', cls: 'sev-high' },
  medium: { label: '中', cls: 'sev-medium' },
  low: { label: '低', cls: 'sev-low' },
}

const targetMeta: Record<string, { label: string; cls: string }> = {
  solution: { label: 'PRD', cls: 'tgt-prd' },
  engineer: { label: '技术设计', cls: 'tgt-tech' },
}

const scoreItems = computed(() => [
  { label: '综合评分', value: props.review.overall_score ?? 0, primary: true },
  { label: 'PRD 评分', value: props.review.prd_score ?? 0, primary: false },
  { label: '技术评分', value: props.review.tech_score ?? 0, primary: false },
])

const hasTargetSplit = computed(() => {
  const targets = new Set((props.review.issues || []).map(i => i.target).filter(t => t === 'solution' || t === 'engineer'))
  return targets.size > 1
})

const filteredIssues = computed(() => {
  const list = props.review.issues || []
  if (targetFilter.value === 'all') return list
  return list.filter(i => i.target === targetFilter.value)
})
</script>

<template>
  <div :class="['review-panel', { card: !borderless, borderless }]">
    <div class="panel-head">
      <ShieldCheck v-if="review.passed" :size="17" style="color:var(--success)" />
      <ShieldX v-else :size="17" style="color:var(--danger)" />
      <span class="head-title">智能评审报告</span>
      <span v-if="reflowCount && reflowCount > 0" class="reflow-pill">返工 {{ reflowCount }} 轮</span>
      <span :class="['badge', review.passed ? 'pass' : 'fail']">
        {{ review.passed ? '评审通过' : '未通过' }}
      </span>
    </div>

    <!-- Scores -->
    <div class="scores-grid">
      <div v-for="item in scoreItems" :key="item.label" :class="['score-card', { primary: item.primary }]">
        <div class="score-top">
          <span class="score-label">{{ item.label }}</span>
          <span class="score-value" :style="{ color: colorForScore(item.value) }">
            {{ item.value.toFixed(1) }}<small>/10</small>
          </span>
        </div>
        <div class="score-bar">
          <div class="score-fill" :style="{ width: pctForScore(item.value), background: colorForScore(item.value) }" />
        </div>
      </div>
    </div>

    <div v-if="review.summary" class="summary">{{ review.summary }}</div>

    <!-- Issues -->
    <div v-if="review.issues?.length" class="section">
      <div class="sect-head">
        <div class="sect-title">
          <AlertTriangle :size="14" style="color:var(--warning)" />
          <span>发现的问题（{{ filteredIssues.length }}）</span>
        </div>
        <div v-if="hasTargetSplit" class="filter-pills">
          <button :class="['pill', { active: targetFilter === 'all' }]" @click="targetFilter = 'all'">全部</button>
          <button :class="['pill', { active: targetFilter === 'solution' }]" @click="targetFilter = 'solution'">PRD</button>
          <button :class="['pill', { active: targetFilter === 'engineer' }]" @click="targetFilter = 'engineer'">技术设计</button>
        </div>
      </div>

      <div class="issue-list">
        <div v-for="(issue, idx) in filteredIssues" :key="idx" class="issue-card">
          <div class="issue-meta">
            <span :class="['sev', severityMeta[issue.severity]?.cls || 'sev-low']">
              {{ severityMeta[issue.severity]?.label || issue.severity }}
            </span>
            <span v-if="targetMeta[issue.target]" :class="['tgt', targetMeta[issue.target]?.cls]">
              {{ targetMeta[issue.target]?.label }}
            </span>
            <span v-if="issue.category" class="cat">{{ issue.category }}</span>
          </div>
          <p class="issue-desc">{{ issue.description }}</p>
          <div v-if="issue.suggestion" class="issue-sugg">
            <Lightbulb :size="13" />
            <span>{{ issue.suggestion }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Suggestions -->
    <div v-if="review.suggestions?.length" class="section">
      <div class="sect-title" style="color:var(--info)">综合优化建议</div>
      <ul class="sugg-list">
        <li v-for="(s, idx) in review.suggestions" :key="idx">{{ s }}</li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.review-panel { padding: 18px; margin-bottom: 16px; }
.review-panel.borderless { padding: 0; margin-bottom: 0; }

.panel-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}
.head-title { font-size: 15px; font-weight: 650; color: var(--text-primary); }
.reflow-pill {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-secondary);
  background: var(--bg-overlay);
  padding: 2px 8px;
  border-radius: 999px;
}
.badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 9px;
  border-radius: 999px;
  margin-left: auto;
}
.badge.pass { background: var(--success-subtle); color: var(--success); }
.badge.fail { background: var(--danger-subtle); color: var(--danger); }

/* ── Scores ──────────────────────────────── */
.scores-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}
.score-card {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--bg-primary);
  border: 1px solid var(--border-light);
}
.score-card.primary {
  background: #f5f9ff;
  border-color: #d7e5ff;
}
.score-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 8px;
}
.score-label { font-size: 12px; color: var(--text-secondary); font-weight: 500; }
.score-value { font-size: 22px; font-weight: 750; line-height: 1; }
.score-value small { font-size: 11px; font-weight: 500; color: var(--text-muted); margin-left: 2px; }
.score-bar {
  height: 5px;
  border-radius: 999px;
  background: var(--border-light);
  overflow: hidden;
}
.score-fill { height: 100%; border-radius: 999px; transition: width 0.25s ease; }

.summary {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.65;
  padding: 12px 14px;
  background: var(--bg-primary);
  border-left: 3px solid var(--accent);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  margin-bottom: 18px;
}

/* ── Issues ──────────────────────────────── */
.section { margin-top: 16px; }
.sect-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.sect-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 650;
  color: var(--text-primary);
}
.filter-pills { display: flex; gap: 4px; }
.pill {
  padding: 3px 9px;
  font-size: 11px;
  font-weight: 500;
  font-family: var(--font-sans);
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-secondary);
  border-radius: 999px;
  cursor: pointer;
  transition: all var(--transition-fast);
}
.pill:hover { color: var(--text-primary); border-color: var(--text-muted); }
.pill.active { background: var(--accent-subtle); border-color: var(--accent); color: var(--accent); }

.issue-list { display: flex; flex-direction: column; gap: 10px; }
.issue-card {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-light);
  background: var(--bg-card);
}
.issue-meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; }
.sev, .tgt, .cat {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 4px;
}
.sev-critical { background: var(--danger-subtle); color: var(--danger); }
.sev-high { background: var(--warning-subtle); color: var(--warning); }
.sev-medium { background: var(--info-subtle); color: var(--info); }
.sev-low { background: var(--bg-overlay); color: var(--text-muted); }
.tgt-prd { background: #f2efff; color: #6d4cd3; }
.tgt-tech { background: #e8f6f3; color: #0f7b6c; }
.cat { font-weight: 500; background: var(--bg-overlay); color: var(--text-secondary); }

.issue-desc { font-size: 13px; color: var(--text-primary); line-height: 1.6; }
.issue-sugg {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--border-light);
  font-size: 12px;
  color: var(--accent);
  display: flex;
  align-items: flex-start;
  gap: 5px;
  line-height: 1.55;
}
.issue-sugg :deep(svg) { flex-shrink: 0; margin-top: 3px; }

.sugg-list {
  margin-top: 8px;
  padding-left: 20px;
}
.sugg-list li {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.65;
  margin-bottom: 6px;
}

@media (max-width: 640px) {
  .scores-grid { grid-template-columns: 1fr; }
}
</style>
