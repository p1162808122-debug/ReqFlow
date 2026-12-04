<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowRight, BookOpen, Bot, Check, Cpu, FileText, GraduationCap, LayoutDashboard, Send, ShieldCheck, SlidersHorizontal, Sparkles, Users } from '@lucide/vue'
import { useTaskApi } from '@/composables/useTaskApi'
import { useTaskStore } from '@/stores/task'
import type { ProviderProfile } from '@/types'

const router = useRouter()
const { createTask, listProviders } = useTaskApi()
const store = useTaskStore()

const userInput = computed({
  get: () => store.draftUserInput,
  set: (value: string) => {
    store.draftUserInput = value
  },
})
const selectedProvider = computed({
  get: () => store.selectedProviderId,
  set: (value: string | null) => {
    store.setSelectedProviderId(value)
  },
})
const submitting = ref(false)
const providers = ref<ProviderProfile[]>([])

onMounted(async () => {
  try {
    providers.value = await listProviders()
    const hasSelected = providers.value.some((item) => item.profile_id === store.selectedProviderId)
    if (!hasSelected) {
      store.setSelectedProviderId(providers.value[0]?.profile_id || null)
    }
  } catch {
    ElMessage.error('读取模型配置失败，请检查后端服务')
  }
})

interface TaskTemplate {
  label: string
  category: string
  icon: typeof Bot
  tone: 'blue' | 'orange' | 'green' | 'violet'
  summary?: string
  text: string
}

const templates: TaskTemplate[] = [
  {
    label: '智能客服与工单 Agent',
    category: 'AI 智能体',
    icon: Bot,
    tone: 'blue',
    summary: '基于 Vue 3 + FastAPI + LangGraph 的智能对话、RAG 检索、人工审批与工单系统',
    text: [
      '设计一个基于 LangGraph 的智能客服与工单处理 Agent 系统，面向电商或 SaaS 企业的终端用户与客服专员，实现常见咨询自动解答、业务自助办理与复杂问题工单转接。',
      '',
      '核心功能：',
      '1. 智能对话与意图路由：基于 LangGraph 状态图识别用户意图（常见咨询、业务查询、售后投诉），维护多轮对话上下文，并通过 SSE 流式返回回复。',
      '2. 知识库管理与问答检索（RAG）：支持管理员上传和维护 FAQ 与产品文档，Agent 在回答咨询类问题时自动检索知识库并附带参考依据。',
      '3. 业务工具调用与人工审批：支持 Agent 调用订单查询、状态核验等业务工具；涉及退款、账号解封等高风险操作时，通过 LangGraph 中断机制暂停并交由人工客服审批后继续执行。',
      '4. 工单流转与会话监控：对 Agent 无法解决或用户要求转人工的会话自动生成工单，支持客服接单处理、记录历史会话轨迹与用户满意度评价。',
      '',
      '技术与架构约束：',
      '- 前后端分离架构：前端采用 Vue 3 + TypeScript + Vite（含用户对话端与客服管理后台），后端采用 Python FastAPI 提供 RESTful API 与 SSE 流式接口。',
      '- Agent 编排采用 LangGraph（含 Checkpointer 持久化对话与审批中断状态），业务数据使用 PostgreSQL（本地可兼容 SQLite），知识库检索采用向量数据库（如 Chroma）。',
      '',
      '非功能要求与范围边界：',
      '- 性能：对话首字流式响应 < 1.5s，知识库检索延迟 < 500ms，支持异步任务与并发会话处理。',
      '- 安全：区分普通用户与客服管理员角色权限（RBAC），敏感数据脱敏、接口限流，并记录高风险审批与工单操作审计日志。',
      '- 可用性：LLM 调用或工具超时支持降级提示与自动转人工工单，服务重启后未完成审批的会话可从 Checkpoint 恢复。',
      '- 首期边界：聚焦 Web 端文字客服与工单闭环，暂不包含语音通话、微信/钉钉多渠道接入及多租户计费。',
    ].join('\n'),
  },
  {
    label: 'Agent Harness 工程平台',
    category: 'AI 工程与评测',
    icon: ShieldCheck,
    tone: 'orange',
    summary: '面向多智能体的门禁修复、回归评测、轨迹回放与安全护栏平台',
    text: [
      '从 0 到 1 设计一个面向 AI 智能体的 Agent Harness 工程平台（服务于 AI 应用开发者与评测工程师），用于保障多智能体工作流在生产环境中的可控性、可评测性与可回放性。',
      '',
      '核心功能模块：',
      '1. 确定性门禁与自动修复引擎（Validation & Repair Loop）：支持为每个智能体节点配置 Schema 校验与业务规则门禁（Gate），校验失败时自动携带精确错误信息触发修复重试与降级策略；',
      '2. 评测集与回归基准（Eval & Benchmark）：支持管理黄金测试数据集、批量并发跑测不同模型或 Prompt 版本、结合规则断言与 LLM-as-a-Judge 自动评分，并生成版本对比报告；',
      '3. 全链路轨迹追踪与断点回放（Trace & Replay）：基于状态快照记录每次节点执行的输入输出、Prompt 版本、Token 消耗、耗时与修复次数，支持从任意历史 Checkpoint 修改参数后重放调试；',
      '4. 预算熔断与安全护栏（Guardrails）：支持单任务 Token、耗时与最大循环步数上限控制、工具调用权限白名单拦截及异常自动熔断；',
      '5. 多模型配置与任务执行中心：支持配置多套 LLM Provider、提交智能体任务并通过 SSE 实时查看执行进度、人工审批中断与最终交付物；',
      '6. Harness 可观测看板：聚合展示门禁通过率、一次修复成功率、各节点延迟分布与评测回归趋势。',
      '',
      '技术栈与约束：',
      '- 采用前后端分离架构：前端使用 Vue 3 + Pinia + Element Plus，后端使用 FastAPI + LangGraph + SQLite（Checkpointer 持久化状态）；',
      '- 需提供完整的 RESTful API 与 SSE 实时流接口；',
      '- 非功能需求需覆盖：高并发评测任务调度与限流（性能）、工具权限隔离与完整审计日志（安全）、基于 Checkpoint 的异常中断恢复与断点续跑（可用性）；',
      '- 首期不包含底层 K8s 集群编排与自定义模型微调训练功能。',
    ].join('\n'),
  },
  {
    label: '在线教育',
    category: '内容与学习',
    icon: GraduationCap,
    tone: 'green',
    summary: '轻量级录播课教学与学习管理平台，支持课程点播、进度跟踪、作业测验与答疑',
    text: [
      '设计一个轻量级、可快速落地的在线教育平台（服务于中小型教培机构或独立讲师与学员），满足日常录播课教学与学习管理需求。',
      '',
      '核心功能模块：',
      '1. 用户与角色权限：支持学员、讲师、管理员三种角色注册登录与基础权限隔离；',
      '2. 课程与视频管理：支持讲师创建课程、上传/关联点播视频（对象存储直传或外链播放）、管理章节目录；',
      '3. 学习进度跟踪：自动记录学员视频观看进度、已完成章节与整体完课率；',
      '4. 作业与在线测验：支持讲师布置作业和客观题测验，学员在线提交，系统自动批改客观题并支持讲师批阅主观题；',
      '5. 课程问答区：支持学员在课程或章节下发帖提问、讲师回复与置顶答疑。',
      '',
      '技术与架构约束：',
      '- 采用前后端分离的轻量级单体架构（无需微服务、无需 K8s 或分布式大集群），单机即可部署运行；',
      '- 提供清晰的 RESTful API 与关系型数据库设计；',
      '- 非功能需求：接口响应稳定、基础防刷与鉴权安全、支持视频断点续播与数据定期备份；',
      '- 首期范围边界：不包含实时直播推流集群、复杂支付结算与个性化推荐算法。',
    ].join('\n'),
  },
  {
    label: '项目管理工具',
    category: '团队协作',
    icon: LayoutDashboard,
    tone: 'violet',
    summary: '轻量级团队任务协作与进度跟踪工具，支持看板、时间线排期、评论与附件管理',
    text: [
      '设计一个轻量级、简单易用的团队项目管理工具（服务于中小型研发或运营团队），满足日常任务协作与进度跟踪需求。',
      '',
      '核心功能模块：',
      '1. 项目与成员管理：支持创建项目、邀请团队成员及分配基础角色（管理员、成员）；',
      '2. 看板与任务管理：支持按状态（待办、进行中、已完成）展示看板视图，支持任务创建、指派负责人、设置优先级与截止日期；',
      '3. 简化时间线视图：支持按起止日期查看项目和任务的甘特图/时间线排期，方便识别延期风险；',
      '4. 任务协作与评论：支持在任务卡片下发表评论、@提醒成员及记录状态变更动态；',
      '5. 轻量附件管理：支持在任务中上传和下载相关文档或附件，并保留基础文件版本记录。',
      '',
      '技术与架构约束：',
      '- 采用前后端分离的轻量级单体架构（无需微服务、无需分布式大集群），单机即可部署运行；',
      '- 提供清晰的 RESTful API 与关系型数据库设计；',
      '- 非功能需求：界面操作响应流畅、项目成员数据权限隔离、支持操作日志与数据定期备份；',
      '- 首期范围边界：不包含复杂的多组织架构审批流、企业级 SSO 单点登录与在线协同文档实时编辑引擎。',
    ].join('\n'),
  },
]

const workflowSteps = ['需求澄清', '方案设计', '工程实现', '智能评审', '交付打包']

function useTemplate(text: string) { userInput.value = text }

async function handleSubmit() {
  if (!userInput.value.trim()) return
  submitting.value = true
  try {
    const resp = await createTask(userInput.value.trim(), selectedProvider.value)
    store.draftUserInput = ''
    store.setTaskId(resp.task_id)
    store.setTaskStatus('queued')
    ElMessage.success('任务已创建，正在启动协作流程')
    router.push({ name: 'detail', params: { id: resp.task_id } })
  } catch {
    ElMessage.error('创建失败，请检查后端服务是否运行')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="create-page animate-in">
    <div class="page-header">
      <div>
        <div class="eyebrow"><Sparkles :size="13" /> AI Delivery Workspace</div>
        <h1>创建任务</h1>
        <p>描述你的业务需求，AI 智能体团队将自动完成全流程交付</p>
      </div>
    </div>

    <div class="composer-grid">
      <div class="input-card card">
        <div class="card-heading">
          <span class="heading-icon"><FileText :size="18" /></span>
          <div>
            <h2>描述你的需求</h2>
            <p>写清楚目标、核心功能和约束，交付结果会更准确</p>
          </div>
        </div>
        <el-input
          v-model="userInput"
          type="textarea"
          :rows="9"
          placeholder="例如：我想开发一个在线教育平台，支持视频课程、直播教学、作业提交和成绩管理..."
          class="custom-textarea"
          :disabled="submitting"
        />
        <div class="model-bar">
          <div class="model-bar-left">
            <span class="model-label"><Cpu :size="14" /> 任务模型</span>
            <el-select
              v-if="providers.length"
              v-model="selectedProvider"
              placeholder="选择任务模型"
              class="model-select"
              :disabled="submitting"
            >
              <el-option
                v-for="item in providers"
                :key="item.profile_id"
                :label="`${item.provider} / ${item.model}`"
                :value="item.profile_id"
              />
            </el-select>
            <span v-else class="model-fallback">暂未配置模型，将使用系统默认模型</span>
          </div>
          <button type="button" class="model-manage-btn" @click="router.push({ name: 'providers' })">
            <SlidersHorizontal :size="13" />
            {{ providers.length ? '管理模型' : '去配置模型' }}
          </button>
        </div>
        <div class="input-footer">
          <span class="char-count">{{ userInput.length }} 字 · 建议 50 字以上</span>
          <el-button class="submit-btn" :loading="submitting" :disabled="!userInput.trim()" @click="handleSubmit">
            <Send :size="15" /> 提交需求
          </el-button>
        </div>
      </div>

      <aside class="workflow-card card">
        <div class="workflow-title"><Users :size="18" /> 智能体协作流程</div>
        <p class="workflow-desc">提交后，系统会自动组织多角色智能体完成以下步骤。</p>
        <div class="workflow-list">
          <div v-for="(step, index) in workflowSteps" :key="step" class="workflow-step">
            <span class="step-index">{{ index + 1 }}</span>
            <span>{{ step }}</span>
            <Check :size="14" />
          </div>
        </div>
        <div class="workflow-tip"><BookOpen :size="15" /> 可在任务详情中实时查看过程并参与审批</div>
      </aside>
    </div>

    <div class="section-head">
      <div><h3 class="section-title">从模板快速开始</h3><p>选择常见场景后仍可继续编辑需求</p></div>
    </div>
    <div class="template-grid">
      <div
        v-for="tpl in templates" :key="tpl.label"
        :class="['tpl-card', 'card', `tpl-${tpl.tone}`]"
        @click="useTemplate(tpl.text)"
      >
        <span class="tpl-icon"><component :is="tpl.icon" :size="20" /></span>
        <div class="tpl-copy">
          <span class="tpl-category">{{ tpl.category }}</span>
          <span class="tpl-name">{{ tpl.label }}</span>
          <span class="tpl-preview">{{ tpl.summary ?? `${tpl.text.substring(0, 48)}...` }}</span>
        </div>
        <ArrowRight :size="17" class="tpl-arrow" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.page-header { margin-bottom: 26px; }
.page-header h1 { font-size: 28px; font-weight: 700; letter-spacing: -0.03em; margin-bottom: 4px; }
.page-header p { font-size: 14px; color: var(--text-secondary); }
.eyebrow { display: flex; align-items: center; gap: 6px; margin-bottom: 7px; color: var(--accent); font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }
.composer-grid { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 18px; margin-bottom: 34px; }
.input-card { padding: 24px; }
.card-heading { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
.card-heading h2 { font-size: 16px; font-weight: 650; }
.card-heading p { margin-top: 2px; font-size: 12px; color: var(--text-muted); }
.heading-icon { display: flex; align-items: center; justify-content: center; width: 42px; height: 42px; border-radius: 12px; color: var(--accent); background: var(--accent-subtle); }

.input-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 10px;
}

.custom-textarea :deep(.el-textarea__inner) {
  background: #fafbfc;
  border: 1px solid var(--border);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 14px;
  line-height: 1.7;
  border-radius: 12px;
  padding: 15px 16px;
  resize: vertical;
  transition: border-color var(--transition-fast);
}
.custom-textarea :deep(.el-textarea__inner):focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-subtle);
}

.input-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
}
.char-count { font-size: 11px; color: var(--text-muted); }

.submit-btn {
  height: 36px;
  padding: 0 18px;
  font-weight: 600;
  font-size: 13px;
  gap: 6px;
  border-radius: 8px;
  background: var(--accent-dark);
  border: 1px solid var(--accent-dark);
  color: #fff;
}
.submit-btn:hover { background: var(--accent); border-color: var(--accent); }
.submit-btn:disabled { opacity: 0.4; }
.workflow-card { padding: 22px; background: linear-gradient(160deg, #fff 45%, #f3f7ff 100%); }
.workflow-title { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 650; }
.workflow-title svg { color: var(--accent); }
.workflow-desc { margin: 8px 0 18px; font-size: 12px; line-height: 1.7; color: var(--text-secondary); }
.workflow-list { display: flex; flex-direction: column; }
.workflow-step { position: relative; display: grid; grid-template-columns: 28px 1fr 16px; align-items: center; gap: 9px; min-height: 42px; font-size: 13px; color: var(--text-secondary); }
.workflow-step:not(:last-child)::after { position: absolute; top: 34px; bottom: -8px; left: 13px; width: 1px; content: ''; background: #dce6fb; }
.step-index { display: flex; align-items: center; justify-content: center; width: 28px; height: 28px; border-radius: 50%; color: var(--accent); background: var(--accent-subtle); font-size: 11px; font-weight: 700; }
.workflow-step > svg { color: var(--success); }
.workflow-tip { display: flex; gap: 7px; margin-top: 17px; padding: 11px; border-radius: 10px; background: rgba(255,255,255,.72); color: var(--text-muted); font-size: 11px; line-height: 1.55; }
.model-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  margin-top: 12px; padding: 10px 12px;
  background: var(--bg-primary); border: 1px solid var(--border-light); border-radius: 10px;
}
.model-bar-left {
  display: flex; align-items: center; gap: 10px; flex: 1; min-width: 0; flex-wrap: wrap;
}
.model-label {
  display: inline-flex; align-items: center; gap: 5px;
  font-size: 12px; font-weight: 600; color: var(--text-secondary); white-space: nowrap;
}
.model-select { flex: 1; min-width: 210px; max-width: 360px; }
.model-fallback { font-size: 12px; color: var(--text-muted); }
.model-manage-btn {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 5px 10px; border-radius: 7px; border: 1px solid var(--border);
  background: var(--bg-card); color: var(--accent); font-size: 12px; font-weight: 500;
  cursor: pointer; white-space: nowrap; transition: all var(--transition-fast);
}
.model-manage-btn:hover { background: var(--accent-subtle); border-color: var(--accent); }

/* ── Templates ───────────────────────────── */
.section-head { margin-bottom: 12px; }
.section-title { font-size: 16px; font-weight: 650; }
.section-head p { margin-top: 2px; font-size: 12px; color: var(--text-muted); }
.template-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }
.tpl-card {
  display: flex; align-items: center; gap: 13px;
  min-width: 0;
  padding: 16px;
  cursor: pointer;
  transition: all var(--transition-fast);
}
.tpl-card:hover { border-color: #bdcdf3; transform: translateY(-2px); }
.tpl-icon { display: flex; align-items: center; justify-content: center; width: 44px; height: 44px; flex-shrink: 0; border-radius: 13px; background: var(--accent-subtle); color: var(--accent); }
.tpl-orange .tpl-icon { color: #d97706; background: #fff4e5; }
.tpl-green .tpl-icon { color: var(--success); background: var(--success-subtle); }
.tpl-violet .tpl-icon { color: #7955d9; background: #f2efff; }
.tpl-copy { display: flex; flex: 1; min-width: 0; flex-direction: column; }
.tpl-category { font-size: 10px; color: var(--text-muted); }
.tpl-name { font-size: 13px; font-weight: 600; }
.tpl-preview {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tpl-arrow { flex-shrink: 0; color: var(--text-muted); }
.tpl-card:hover .tpl-arrow { color: var(--accent); transform: translateX(2px); }

@media (max-width: 900px) { .composer-grid { grid-template-columns: 1fr; } .workflow-card { display: none; } }
@media (max-width: 620px) { .page-header h1 { font-size: 24px; } .template-grid { grid-template-columns: 1fr; } .input-card { padding: 18px; } }
</style>
