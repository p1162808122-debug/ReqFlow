import type {
  CodeScaffold,
  PRDDocument,
  TaskStatusResponse,
  TechnicalDesign,
} from '@/types'

export interface NormalizedScaffoldFile {
  path: string
  purpose: string
  skeleton: string
}

function formatPayload(value: unknown): string {
  if (value === null || value === undefined || value === '') return ''
  if (typeof value === 'string') return value.trim()
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

export function buildPRDMarkdown(prd: PRDDocument): string {
  let md = `# ${prd.product_name || '产品需求文档 (PRD)'}\n\n`
  if (prd.positioning) {
    md += `## 产品定位\n${prd.positioning}\n\n`
  }
  if (prd.user_stories?.length) {
    md += '## 用户故事\n'
    for (const s of prd.user_stories) {
      md += `- **作为** ${s.role}，**我希望** ${s.action}，**从而** ${s.benefit}\n`
    }
    md += '\n'
  }
  if (prd.feature_modules?.length) {
    md += '## 功能模块\n'
    for (const m of prd.feature_modules) {
      md += `### ${m.name}${m.priority ? ` (${m.priority})` : ''}\n${m.description || ''}\n`
      if (m.sub_features?.length) {
        for (const sf of m.sub_features) md += `- ${sf}\n`
      }
      md += '\n'
    }
  }
  if (prd.user_flows?.length) {
    md += '## 用户流程\n'
    for (const f of prd.user_flows) {
      md += `### ${f.name}\n`
      for (let i = 0; i < (f.steps || []).length; i++) {
        md += `${i + 1}. ${f.steps[i]}\n`
      }
      md += '\n'
    }
  }
  if (prd.non_functional_requirements?.length) {
    md += '## 非功能性需求\n'
    for (const n of prd.non_functional_requirements) {
      md += `- **${n.category}**：${n.description}${n.metric ? `（${n.metric}）` : ''}\n`
    }
    md += '\n'
  }
  if (prd.success_metrics?.length) {
    md += '## 成功指标\n'
    for (const m of prd.success_metrics) md += `- ${m}\n`
    md += '\n'
  }
  if (prd.out_of_scope?.length) {
    md += '## 不在范围内\n'
    for (const o of prd.out_of_scope) md += `- ${o}\n`
  }
  return md.trim()
}

export function buildDesignMarkdown(d: TechnicalDesign): string {
  let md = '# 技术设计方案\n\n'
  if (d.architecture_overview) {
    md += `## 架构概述\n${d.architecture_overview}\n\n`
  }
  if (d.architecture_style) {
    md += `**架构风格**：${d.architecture_style}\n\n`
  }
  if (d.services?.length) {
    md += '## 服务组件\n'
    for (const svc of d.services) {
      md += `### ${svc.name}\n${svc.responsibility || ''}\n`
      if (svc.tech_stack?.length) {
        md += `\n**技术栈**：${svc.tech_stack.join('、')}\n`
      }
      md += '\n'
    }
  }
  const db = d.db_schema
  if (db) {
    md += '## 数据库设计\n'
    md += `**数据库类型**：${db.database_type || 'PostgreSQL'}\n\n`
    for (const t of db.tables || []) {
      md += `### ${t.table_name}\n${t.description || ''}\n\n`
      if (t.columns?.length) {
        md += '| 列名 | 类型 | 可空 | 描述 |\n|------|------|------|------|\n'
        for (const c of t.columns) {
          md += `| ${c.name} | ${c.type} | ${c.nullable} | ${c.description || ''} |\n`
        }
        md += '\n'
      }
      if (t.indexes?.length) md += `**索引**：${t.indexes.join('；')}\n\n`
    }
    if (db.relationships?.length) {
      md += `**表间关系**：\n`
      for (const rel of db.relationships) md += `- ${rel}\n`
      md += '\n'
    }
  }
  if (d.api_endpoints?.length) {
    md += '## API 设计\n'
    for (const a of d.api_endpoints) {
      md += `### ${a.auth_required ? '🔒' : '🔓'} \`${a.method}\` ${a.path}\n${a.description || ''}\n`
      const reqStr = formatPayload(a.request_body)
      const resStr = formatPayload(a.response_body)
      if (reqStr) {
        md += reqStr.includes('\n')
          ? `\n**请求体**：\n\`\`\`json\n${reqStr}\n\`\`\`\n`
          : `\n**请求体**：\`${reqStr}\`\n`
      }
      if (resStr) {
        md += resStr.includes('\n')
          ? `\n**响应体**：\n\`\`\`json\n${resStr}\n\`\`\`\n`
          : `\n**响应体**：\`${resStr}\`\n`
      }
      md += '\n'
    }
  }
  if (d.tech_risks?.length) {
    md += '## 技术风险\n'
    for (const r of d.tech_risks) {
      md += `### ${r.risk}（影响：${r.impact}）\n`
      if (r.mitigation) md += `**缓解措施**：${r.mitigation}\n`
      md += '\n'
    }
  }
  return md.trim()
}

export function normalizeDirectoryStructure(raw: CodeScaffold['directory_structure'] | undefined): string {
  if (!raw) return ''
  if (typeof raw === 'string') return raw.trim()
  if (Array.isArray(raw)) {
    return raw
      .map(item => (typeof item === 'string' ? item : JSON.stringify(item)))
      .filter(Boolean)
      .join('\n')
  }
  if (typeof raw === 'object') {
    return JSON.stringify(raw, null, 2)
  }
  return String(raw)
}

export function normalizeKeyFiles(raw: CodeScaffold['key_files'] | undefined): NormalizedScaffoldFile[] {
  if (!Array.isArray(raw)) return []
  const result: NormalizedScaffoldFile[] = []
  for (const item of raw) {
    if (typeof item === 'string') {
      const trimmed = item.trim()
      if (!trimmed) continue
      const match = trimmed.match(/^([^\s：:]+)[：:]\s*(.+)$/)
      if (match) {
        result.push({ path: match[1] ?? trimmed, purpose: match[2] ?? '', skeleton: '' })
      } else {
        result.push({ path: trimmed, purpose: '', skeleton: '' })
      }
    } else if (item && typeof item === 'object') {
      const path = String(item.path || '').trim()
      const purpose = String(item.purpose || '').trim()
      const skeleton = String(item.skeleton || '').trim()
      if (path || purpose || skeleton) {
        result.push({ path: path || '未命名文件', purpose, skeleton })
      }
    }
  }
  return result
}

export function hasCodeScaffold(scaffold: CodeScaffold | null | undefined): boolean {
  if (!scaffold) return false
  return Boolean(
    normalizeDirectoryStructure(scaffold.directory_structure) ||
    normalizeKeyFiles(scaffold.key_files).length > 0 ||
    (scaffold.dependencies && scaffold.dependencies.length > 0),
  )
}

export function buildCodeScaffoldMarkdown(scaffold: CodeScaffold): string {
  let md = '# 代码骨架方案\n\n'
  const tree = normalizeDirectoryStructure(scaffold.directory_structure)
  if (tree) {
    md += `## 目录结构\n\`\`\`text\n${tree}\n\`\`\`\n\n`
  }
  if (scaffold.dependencies?.length) {
    md += '## 核心依赖\n'
    for (const dep of scaffold.dependencies) md += `- \`${dep}\`\n`
    md += '\n'
  }
  const files = normalizeKeyFiles(scaffold.key_files)
  if (files.length) {
    md += '## 关键文件说明\n'
    for (const f of files) {
      md += `### \`${f.path}\`\n`
      if (f.purpose) md += `${f.purpose}\n\n`
      if (f.skeleton) md += `\`\`\`\n${f.skeleton}\n\`\`\`\n\n`
    }
  }
  return md.trim()
}

export function hasUserManual(data: TaskStatusResponse | null | undefined): boolean {
  if (!data) return false
  const stored = data.user_manual
  if (stored && typeof stored === 'object' && Object.keys(stored).length > 0) return true
  return Boolean(data.prd_doc)
}

export function buildUserManualMarkdown(data: TaskStatusResponse): string {
  const stored = data.user_manual
  if (stored && typeof stored === 'object' && Object.keys(stored).length > 0) {
    const title = String(stored.title || `${data.prd_doc?.product_name || '产品'} 使用说明书`)
    const positioning = String(stored.positioning || '')
    const audience = String(stored.target_audience || '')
    const quickStart = Array.isArray(stored.quick_start) ? stored.quick_start : []
    const features = Array.isArray(stored.features) ? stored.features : []
    const flows = Array.isArray(stored.flows) ? stored.flows : []
    const runtimeNotes = String(stored.runtime_notes || '')
    const notes = Array.isArray(stored.notes) ? stored.notes : []

    let md = `# ${title}\n\n`
    if (positioning) md += `## 产品简介\n${positioning}\n\n`
    if (audience) md += `## 适用对象\n${audience}\n\n`
    if (quickStart.length) {
      md += '## 快速开始\n'
      quickStart.forEach((step, idx) => { md += `${idx + 1}. ${String(step)}\n` })
      md += '\n'
    }
    if (features.length) {
      md += '## 核心功能说明\n'
      for (const f of features) {
        if (!f || typeof f !== 'object') continue
        const rec = f as Record<string, unknown>
        md += `### ${String(rec.name || '功能模块')}\n${String(rec.description || '')}\n`
        const items = Array.isArray(rec.items) ? rec.items : []
        for (const item of items) md += `- ${String(item)}\n`
        md += '\n'
      }
    }
    if (flows.length) {
      md += '## 推荐使用流程\n'
      for (const flow of flows) {
        if (!flow || typeof flow !== 'object') continue
        const rec = flow as Record<string, unknown>
        md += `### ${String(rec.name || '操作流程')}\n`
        const steps = Array.isArray(rec.steps) ? rec.steps : []
        steps.forEach((step, idx) => { md += `${idx + 1}. ${String(step)}\n` })
        md += '\n'
      }
    }
    if (runtimeNotes) md += `## 技术与运行说明\n${runtimeNotes}\n\n`
    if (notes.length) {
      md += '## 注意事项\n'
      for (const n of notes) md += `- ${String(n)}\n`
    }
    return md.trim()
  }

  // Synthesize directly from PRD + Technical Design + Clarified Requirement
  const prd = data.prd_doc
  const design = data.technical_design
  const clarified = data.clarified_requirement
  if (!prd) return ''

  let md = `# ${prd.product_name || '产品'} 使用说明书\n\n`
  if (prd.positioning) {
    md += `## 产品简介\n${prd.positioning}\n\n`
  }

  const roles = Array.from(
    new Set((prd.user_stories || []).map(s => s.role?.trim()).filter(Boolean)),
  )
  const audience = clarified?.target_audience || (roles.length ? roles.join('、') : '目标用户与系统使用者')
  md += `## 适用对象\n${audience}\n\n`

  if (prd.user_flows?.length && prd.user_flows[0]?.steps?.length) {
    md += `## 快速上手（${prd.user_flows[0].name}）\n`
    prd.user_flows[0].steps.forEach((step, idx) => {
      md += `${idx + 1}. ${step}\n`
    })
    md += '\n'
  } else if (prd.feature_modules?.length) {
    md += '## 快速上手\n'
    prd.feature_modules.slice(0, 4).forEach((m, idx) => {
      md += `${idx + 1}. 进入「${m.name}」：${m.description}\n`
    })
    md += '\n'
  }

  if (prd.feature_modules?.length) {
    md += '## 核心功能说明\n'
    for (const m of prd.feature_modules) {
      md += `### ${m.name}${m.priority ? `（${m.priority}）` : ''}\n${m.description || ''}\n`
      for (const sub of m.sub_features || []) {
        md += `- ${sub}\n`
      }
      md += '\n'
    }
  }

  if (prd.user_flows?.length) {
    md += '## 推荐使用流程\n'
    for (const flow of prd.user_flows) {
      md += `### ${flow.name}\n`
      ;(flow.steps || []).forEach((step, idx) => {
        md += `${idx + 1}. ${step}\n`
      })
      md += '\n'
    }
  }

  if (design) {
    md += '## 技术与部署说明\n'
    if (design.architecture_style) md += `- **架构形态**：${design.architecture_style}\n`
    if (design.db_schema?.database_type) md += `- **数据存储**：${design.db_schema.database_type}\n`
    if (design.services?.length) {
      const stacks = Array.from(
        new Set(design.services.flatMap(s => s.tech_stack || []).filter(Boolean)),
      )
      if (stacks.length) md += `- **主要技术栈**：${stacks.join('、')}\n`
    }
    if (design.architecture_overview) {
      md += `\n${design.architecture_overview}\n`
    }
    md += '\n'
  }

  const cautions: string[] = []
  for (const nfr of prd.non_functional_requirements || []) {
    cautions.push(`**${nfr.category}要求**：${nfr.description}${nfr.metric ? `（指标：${nfr.metric}）` : ''}`)
  }
  for (const out of prd.out_of_scope || []) {
    cautions.push(`**暂不支持范围**：${out}`)
  }
  if (cautions.length) {
    md += '## 注意事项与边界说明\n'
    for (const c of cautions) md += `- ${c}\n`
  }

  return md.trim()
}

export function downloadTextFile(filename: string, content: string, mimeType = 'text/markdown;charset=utf-8'): void {
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}
