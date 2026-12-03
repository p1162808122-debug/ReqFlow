<script setup lang="ts">
import { computed, ref, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, Check, Cpu, KeyRound, PlugZap, RefreshCw, Server, Trash2, X } from '@lucide/vue'
import { useTaskApi } from '@/composables/useTaskApi'
import { useTaskStore } from '@/stores/task'
import type { ProviderPayload, ProviderProfile, ProviderTestResponse } from '@/types'

interface ProviderPreset {
  key: string
  label: string
  provider: string
  baseUrl: string
  model: string
}

const PRESETS: ProviderPreset[] = [
  { key: 'openai_compatible', label: 'OpenAI 兼容（通用）', provider: 'openai_compatible', baseUrl: '', model: '' },
  { key: 'deepseek', label: 'DeepSeek', provider: 'deepseek', baseUrl: 'https://api.deepseek.com', model: 'deepseek-chat' },
  { key: 'tokenhub', label: '腾讯混元 (TokenHub)', provider: 'tokenhub', baseUrl: 'https://tokenhub.tencentmaas.com/v1', model: 'hy4-flash' },
]

const CAPABILITY_LABELS: Array<{ key: 'text_generation' | 'structured_output' | 'tool_calling'; label: string }> = [
  { key: 'text_generation', label: '文本生成' },
  { key: 'structured_output', label: '结构化输出' },
  { key: 'tool_calling', label: '工具调用' },
]

const router = useRouter()
const store = useTaskStore()
const { listProviders, testProvider, fetchProviderModels, createProvider, deleteProvider } = useTaskApi()

const providers = ref<ProviderProfile[]>([])
const loading = ref(false)
const fetchingModels = ref(false)
const testing = ref(false)
const saving = ref(false)
const deletingId = ref<string | null>(null)
const activePreset = ref<string>('openai_compatible')
const lastTestResult = ref<ProviderTestResponse | null>(null)
const probeHint = computed(() => {
  if (!lastTestResult.value) {
    return '点击「测试连接」可提前校验连通性与三项能力；直接保存时也会自动检测。'
  }
  const allOk = CAPABILITY_LABELS.every((cap) => lastTestResult.value?.capabilities?.[cap.key])
  return allOk
    ? '三项能力探测已通过，可直接点击「验证能力并保存」。'
    : '部分能力未通过探测，请确认模型兼容性后再保存。'
})
const availableModels = ref<string[]>([])
const manualModelInput = ref(false)
const fetchedForUrl = ref('')

const form = ref<ProviderPayload>({
  provider: 'openai_compatible',
  base_url: '',
  model: '',
  api_key: '',
})

watch(() => form.value.base_url, (nextUrl) => {
  if (fetchedForUrl.value && nextUrl.trim().replace(/\/+$/, '') !== fetchedForUrl.value) {
    availableModels.value = []
    manualModelInput.value = false
    fetchedForUrl.value = ''
  }
})

function applyPreset(preset: ProviderPreset) {
  const prevPreset = PRESETS.find((item) => item.key === activePreset.value)
  activePreset.value = preset.key
  form.value.provider = preset.provider
  if (preset.baseUrl) {
    form.value.base_url = preset.baseUrl
    form.value.model = preset.model
  } else if (prevPreset && prevPreset.baseUrl) {
    if (form.value.base_url === prevPreset.baseUrl) form.value.base_url = ''
    if (form.value.model === prevPreset.model) form.value.model = ''
  }
  availableModels.value = []
  manualModelInput.value = false
  fetchedForUrl.value = ''
  lastTestResult.value = null
}

async function handleFetchModels() {
  const baseUrl = form.value.base_url.trim()
  const apiKey = form.value.api_key.trim()
  if (!apiKey || !baseUrl) {
    ElMessage.warning('请先填写 API Key 和 Base URL，再获取模型列表')
    return
  }
  fetchingModels.value = true
  try {
    const result = await fetchProviderModels({ base_url: baseUrl, api_key: apiKey })
    availableModels.value = result.models || []
    fetchedForUrl.value = result.base_url
    manualModelInput.value = false
    if (!availableModels.value.length) {
      ElMessage.info('该地址未返回可用模型列表，请手动输入模型名称')
      return
    }
    if (!form.value.model.trim()) {
      form.value.model = availableModels.value[0]
    }
    ElMessage.success(`已获取 ${availableModels.value.length} 个可用模型`)
  } catch (error: any) {
    ElMessage.warning(error?.response?.data?.detail || '获取模型列表失败，你仍可手动输入模型名称')
  } finally {
    fetchingModels.value = false
  }
}

function normalizedPayload(): ProviderPayload | null {
  const payload: ProviderPayload = {
    provider: form.value.provider.trim(),
    base_url: form.value.base_url.trim(),
    model: form.value.model.trim(),
    api_key: form.value.api_key.trim(),
  }
  if (!payload.provider || !payload.api_key || !payload.base_url || !payload.model) {
    ElMessage.warning('请填写完整的标识、API Key、Base URL 和模型名称')
    return null
  }
  return payload
}

async function fetchProviders() {
  loading.value = true
  try {
    providers.value = await listProviders()
    const hasSelected = providers.value.some((item) => item.profile_id === store.selectedProviderId)
    if (!hasSelected) {
      store.setSelectedProviderId(providers.value[0]?.profile_id || null)
    }
  } catch {
    ElMessage.error('读取模型配置失败，请检查后端服务')
  } finally {
    loading.value = false
  }
}

async function handleTest() {
  const payload = normalizedPayload()
  if (!payload) return
  testing.value = true
  try {
    const result = await testProvider(payload)
    lastTestResult.value = result
    const requiredOk = result.capabilities?.structured_output && result.capabilities?.tool_calling
    if (requiredOk) {
      ElMessage.success('连接和核心能力探测全部通过')
    } else {
      ElMessage.warning('连接成功，但部分必需能力未通过探测，请查看下方结果')
    }
  } catch (error: any) {
    lastTestResult.value = null
    ElMessage.error(error?.response?.data?.detail || '模型连接测试失败')
  } finally {
    testing.value = false
  }
}

async function handleSave() {
  const payload = normalizedPayload()
  if (!payload) return
  saving.value = true
  try {
    const saved = await createProvider(payload)
    providers.value.unshift(saved)
    store.setSelectedProviderId(saved.profile_id)
    form.value.api_key = ''
    lastTestResult.value = null
    const checks = saved.capabilities || {}
    const passed = CAPABILITY_LABELS.filter((item) => checks[item.key]).length
    ElMessage.success(`模型能力验证通过 ${passed}/${CAPABILITY_LABELS.length}，已保存并设为当前选用`)
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '模型验证保存失败')
  } finally {
    saving.value = false
  }
}

async function handleDelete(item: ProviderProfile) {
  try {
    await ElMessageBox.confirm(
      `删除后，尚未开始运行的排队任务若绑定了此配置将会执行失败；已完成任务后续 Chat 将回退到后端默认模型。确定删除「${item.provider} / ${item.model}」吗？`,
      '确认删除模型配置',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
    deletingId.value = item.profile_id
    await deleteProvider(item.profile_id)
    providers.value = providers.value.filter((p) => p.profile_id !== item.profile_id)
    if (store.selectedProviderId === item.profile_id) {
      store.setSelectedProviderId(providers.value[0]?.profile_id || null)
    }
    ElMessage.success('模型配置已删除')
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') {
      ElMessage.error(error?.response?.data?.detail || '删除模型配置失败')
    }
  } finally {
    deletingId.value = null
  }
}

onMounted(fetchProviders)
</script>

<template>
  <div class="providers-page animate-in">
    <div class="page-header">
      <div>
        <div class="eyebrow"><Cpu :size="13" /> Model Providers</div>
        <h1>模型配置</h1>
        <p>集中管理兼容 OpenAI 协议的模型接口，创建任务时可直接选用</p>
      </div>
      <div class="header-actions">
        <el-button class="btn-secondary" :loading="loading" @click="fetchProviders">
          <RefreshCw :size="14" /> 刷新
        </el-button>
        <el-button class="btn-primary" @click="router.push({ name: 'create' })">
          <ArrowLeft :size="14" /> 返回创建任务
        </el-button>
      </div>
    </div>

    <div class="providers-grid">
      <!-- Form Card -->
      <section class="form-card card">
        <div class="section-title">新增模型配置（兼容 OpenAI）</div>
        <p class="section-desc">
          API Key 仅保存在本地服务数据库中用于任务调用，不会写入任务快照。
        </p>

        <div class="preset-block">
          <span class="field-label">快捷预设</span>
          <div class="preset-row">
            <button
              v-for="preset in PRESETS"
              :key="preset.key"
              type="button"
              :class="['preset-btn', { active: activePreset === preset.key }]"
              @click="applyPreset(preset)"
            >
              {{ preset.label }}
            </button>
          </div>
        </div>

        <div class="field-group">
          <label class="field-label">厂商 / 接口标识</label>
          <el-input v-model="form.provider" placeholder="例如 openai_compatible、deepseek、tokenhub" />
        </div>

        <div class="field-group">
          <label class="field-label">API Key</label>
          <el-input v-model="form.api_key" type="password" show-password placeholder="输入对应平台的 API Key" />
        </div>

        <div class="field-group">
          <label class="field-label">OpenAI 兼容地址（Base URL）</label>
          <el-input
            v-model="form.base_url"
            placeholder="例如 https://api.openai.com/v1（通常到 /v1 为止）"
          />
        </div>

        <div class="field-group">
          <div class="field-label-row">
            <label class="field-label">模型名称（Model ID）</label>
            <div v-if="availableModels.length" class="model-hint-actions">
              <span class="model-count">共 {{ availableModels.length }} 个</span>
              <button
                type="button"
                class="toggle-mode-btn"
                @click="manualModelInput = !manualModelInput"
              >
                {{ manualModelInput ? '从列表选择' : '改用手动输入' }}
              </button>
            </div>
          </div>
          <div class="model-input-row">
            <el-select
              v-if="availableModels.length && !manualModelInput"
              v-model="form.model"
              filterable
              allow-create
              default-first-option
              clearable
              placeholder="搜索并选择模型，或直接输入名称"
              class="model-select"
            >
              <el-option v-for="modelId in availableModels" :key="modelId" :label="modelId" :value="modelId" />
            </el-select>
            <el-input
              v-else
              v-model="form.model"
              placeholder="例如 gpt-4o、hy4-flash、deepseek-chat"
            />
            <el-button
              class="btn-secondary fetch-btn"
              :loading="fetchingModels"
              :disabled="saving || testing"
              @click="handleFetchModels"
            >
              获取模型
            </el-button>
          </div>
        </div>

        <div class="form-actions">
          <el-button class="btn-secondary" :loading="testing" :disabled="saving" @click="handleTest">
            <PlugZap :size="14" /> 测试连接
          </el-button>
          <el-button type="primary" class="save-btn" :loading="saving" :disabled="testing" @click="handleSave">
            验证能力并保存
          </el-button>
        </div>

        <div :class="['probe-result', { idle: !lastTestResult }]">
          <div class="probe-header">
            <span class="probe-title">
              {{ lastTestResult ? '最近一次探测结果' : '能力探测状态' }}
            </span>
            <span v-if="!lastTestResult || testing" class="probe-status-note">
              {{ testing ? '探测中...' : '待测试' }}
            </span>
          </div>
          <div class="cap-row">
            <span
              v-for="cap in CAPABILITY_LABELS"
              :key="cap.key"
              :class="[
                'cap-pill',
                lastTestResult
                  ? lastTestResult.capabilities[cap.key]
                    ? 'ok'
                    : 'fail'
                  : 'pending',
              ]"
            >
              <Check v-if="lastTestResult && lastTestResult.capabilities[cap.key]" :size="11" />
              <X v-else-if="lastTestResult" :size="11" />
              {{ cap.label }}
            </span>
          </div>
          <div v-if="lastTestResult && Object.keys(lastTestResult.probe_errors || {}).length" class="probe-errors">
            <div v-for="(err, key) in lastTestResult.probe_errors" :key="key">
              {{ key }}：{{ err }}
            </div>
          </div>
          <p v-else class="probe-hint">
            {{ probeHint }}
          </p>
        </div>
      </section>

      <!-- Saved Profiles Card -->
      <div class="list-slot">
        <section class="list-card card">
          <div class="list-head">
            <div>
              <div class="section-title">已保存模型</div>
              <p class="section-desc">共 {{ providers.length }} 个可用配置；未选择时将回退到后端默认配置</p>
            </div>
          </div>

          <div v-if="!providers.length && !loading" class="empty-list">
            <Server :size="32" />
            <h3>暂无自定义模型配置</h3>
            <p>在左侧填入 OpenAI 兼容接口地址并保存后，即可在创建任务时切换选用。</p>
          </div>

          <div v-else class="profile-list">
            <div
              v-for="item in providers"
              :key="item.profile_id"
              :class="['profile-item', { selected: store.selectedProviderId === item.profile_id }]"
            >
              <div class="profile-top">
                <div class="profile-identity">
                  <span class="profile-icon"><KeyRound :size="15" /></span>
                  <div class="profile-names">
                    <div class="profile-title-row">
                      <strong>{{ item.provider }} / {{ item.model }}</strong>
                      <span v-if="store.selectedProviderId === item.profile_id" class="selected-badge">
                        当前选用
                      </span>
                    </div>
                    <div class="profile-url">{{ item.base_url }}</div>
                  </div>
                </div>

                <div class="profile-actions">
                  <el-button
                    v-if="store.selectedProviderId !== item.profile_id"
                    size="small"
                    class="btn-secondary use-btn"
                    @click="store.setSelectedProviderId(item.profile_id)"
                  >
                    设为选用
                  </el-button>
                  <el-button
                    size="small"
                    type="danger"
                    plain
                    :loading="deletingId === item.profile_id"
                    @click="handleDelete(item)"
                  >
                    <Trash2 :size="13" /> 删除
                  </el-button>
                </div>
              </div>

              <div class="profile-meta">
                <div class="cap-row">
                  <span
                    v-for="cap in CAPABILITY_LABELS"
                    :key="cap.key"
                    :class="['cap-pill', item.capabilities?.[cap.key] ? 'ok' : 'fail']"
                  >
                    <Check v-if="item.capabilities?.[cap.key]" :size="11" />
                    <X v-else :size="11" />
                    {{ cap.label }}
                  </span>
                </div>
                <span class="profile-id">ID · {{ item.profile_id }}</span>
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page-header {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 16px;
  margin-bottom: 24px; flex-wrap: wrap;
}
.page-header h1 { font-size: 28px; font-weight: 700; letter-spacing: -0.03em; margin-bottom: 4px; }
.page-header p { font-size: 14px; color: var(--text-secondary); }
.eyebrow {
  display: flex; align-items: center; gap: 6px; margin-bottom: 7px;
  color: var(--accent); font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
}
.header-actions { display: flex; gap: 8px; }
.header-actions :deep(.el-button + .el-button),
.form-actions :deep(.el-button + .el-button),
.profile-actions :deep(.el-button + .el-button) { margin-left: 0; }
.btn-secondary {
  background: var(--bg-card); border: 1px solid var(--border); color: var(--text-secondary);
  font-size: 12px; border-radius: 8px; height: 34px; display: inline-flex; align-items: center; gap: 5px;
}
.btn-secondary:hover { border-color: var(--text-muted); color: var(--text-primary); }
.btn-primary {
  background: var(--accent-dark); border: 1px solid var(--accent-dark); color: #fff;
  font-weight: 600; font-size: 12px; border-radius: 8px; height: 34px; display: inline-flex; align-items: center; gap: 5px;
}
.btn-primary:hover { background: var(--accent); border-color: var(--accent); }

.providers-grid {
  display: grid; grid-template-columns: minmax(360px, 448px) minmax(0, 1fr); gap: 20px; align-items: stretch;
}
.form-card, .list-card { padding: 24px; }
.section-title { font-size: 15px; font-weight: 650; color: var(--text-primary); }
.section-desc { margin-top: 4px; font-size: 12px; color: var(--text-muted); line-height: 1.55; }

.preset-block { margin-top: 16px; }
.preset-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.preset-btn {
  padding: 5px 10px; font-size: 11px; font-weight: 500;
  background: var(--bg-primary); border: 1px solid var(--border); border-radius: 7px;
  color: var(--text-secondary); cursor: pointer; transition: all var(--transition-fast);
}
.preset-btn:hover { border-color: var(--text-muted); color: var(--text-primary); }
.preset-btn.active { background: var(--accent-subtle); border-color: var(--accent); color: var(--accent); font-weight: 600; }

.field-group { margin-top: 15px; }
.field-label-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.field-label-row .field-label { margin-bottom: 0; }
.field-label { display: block; font-size: 12px; font-weight: 600; color: var(--text-secondary); margin-bottom: 6px; }
.model-hint-actions { display: flex; align-items: center; gap: 8px; }
.model-count { font-size: 11px; color: var(--text-muted); }
.toggle-mode-btn {
  border: 0; padding: 0; background: transparent;
  color: var(--accent); font-size: 11px; font-weight: 500; cursor: pointer;
}
.toggle-mode-btn:hover { text-decoration: underline; }
.model-input-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; }
.model-select { width: 100%; }
.fetch-btn { height: 32px; padding: 0 11px; font-size: 12px; }

.form-actions { display: grid; grid-template-columns: auto 1fr; gap: 8px; margin-top: 20px; }
.save-btn { height: 34px; font-weight: 600; font-size: 12px; border-radius: 8px; }

.probe-result {
  margin-top: 16px; padding: 13px 14px; border-radius: var(--radius-md);
  background: var(--bg-primary); border: 1px solid var(--border-light);
}
.probe-header {
  display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px;
}
.probe-title { font-size: 11px; font-weight: 600; color: var(--text-secondary); }
.probe-status-note { font-size: 11px; color: var(--text-muted); }
.probe-hint { margin-top: 8px; font-size: 11px; color: var(--text-muted); line-height: 1.5; }
.probe-errors { margin-top: 8px; font-size: 11px; color: var(--danger); line-height: 1.5; }

.list-slot { position: relative; min-width: 0; min-height: 0; }
.list-card {
  position: absolute; inset: 0;
  display: flex; flex-direction: column; overflow: hidden;
}
.list-head { flex-shrink: 0; margin-bottom: 14px; }
.empty-list {
  flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 32px 20px; text-align: center; color: var(--text-muted);
}
.empty-list svg { margin-bottom: 10px; color: var(--text-placeholder); }
.empty-list h3 { font-size: 14px; color: var(--text-primary); margin-bottom: 4px; }
.empty-list p { font-size: 12px; }

.profile-list {
  flex: 1; min-height: 0; overflow-y: auto;
  display: flex; flex-direction: column; gap: 10px;
  padding-right: 4px;
}
.profile-item {
  flex-shrink: 0;
  padding: 13px 15px; border: 1px solid var(--border-light); border-radius: var(--radius-md);
  background: var(--bg-primary); transition: border-color var(--transition-fast);
}
.profile-item.selected {
  border-color: #b7cffd; background: var(--bg-card-hover);
}
.profile-top {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
}
.profile-identity { display: flex; align-items: flex-start; gap: 10px; min-width: 0; }
.profile-icon {
  display: flex; align-items: center; justify-content: center;
  width: 32px; height: 32px; border-radius: 9px; flex-shrink: 0;
  background: var(--accent-subtle); color: var(--accent);
}
.profile-names { min-width: 0; }
.profile-title-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.profile-title-row strong { font-size: 13px; color: var(--text-primary); word-break: break-word; }
.selected-badge {
  font-size: 10px; font-weight: 600; padding: 1px 7px; border-radius: 999px;
  background: var(--success-subtle); color: var(--success);
}
.profile-url {
  margin-top: 2px; font-size: 11px; font-family: var(--font-mono);
  color: var(--text-muted); word-break: break-all;
}
.profile-actions { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.use-btn { height: 26px; padding: 0 10px; font-size: 11px; }

.profile-meta {
  display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  margin-top: 9px; padding-top: 9px; border-top: 1px solid var(--border-light);
}
.cap-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.cap-pill {
  display: inline-flex; align-items: center; gap: 4px;
  padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 500;
}
.cap-pill.ok { background: var(--success-subtle); color: var(--success); }
.cap-pill.fail { background: var(--danger-subtle); color: var(--danger); }
.cap-pill.pending { background: var(--bg-card); border: 1px solid var(--border); color: var(--text-muted); }
.profile-id { font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); }

@media (max-width: 960px) {
  .providers-grid { grid-template-columns: 1fr; }
  .list-slot { position: static; }
  .list-card { position: static; max-height: 560px; }
}
</style>
