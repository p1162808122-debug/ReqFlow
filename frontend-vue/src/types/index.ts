// Pydantic-aligned type definitions for the Multi-Agent System

export interface UserStory {
  role: string
  action: string
  benefit: string
}

export interface FeatureModule {
  name: string
  description: string
  priority: 'P0' | 'P1' | 'P2'
  sub_features: string[]
}

export interface UserFlow {
  name: string
  steps: string[]
}

export interface NonFunctionalRequirement {
  category: string
  description: string
  metric: string
}

export interface PRDDocument {
  product_name: string
  positioning: string
  user_stories: UserStory[]
  feature_modules: FeatureModule[]
  user_flows: UserFlow[]
  non_functional_requirements: NonFunctionalRequirement[]
  success_metrics: string[]
  out_of_scope: string[]
}

export interface ClarificationQuestion {
  question: string
  options: string[]
  allow_multiple?: boolean
  recommended_option?: string
}

export interface ClarifiedRequirement {
  summary?: string
  goal?: string
  target_audience?: string
  core_features?: unknown[]
  constraints?: string[]
  open_questions: ClarificationQuestion[]
}

export interface ServiceComponent {
  name: string
  responsibility: string
  tech_stack: string[]
}

export interface DBTable {
  table_name: string
  description: string
  columns: Array<{ name: string; type: string; nullable: string; description: string }>
  indexes: string[]
  related_features: string[]
}

export interface DBSchema {
  database_type: string
  tables: DBTable[]
  relationships: string[]
}

export interface APIEndpoint {
  method: 'GET' | 'POST' | 'PUT' | 'DELETE' | string
  path: string
  description: string
  request_body: unknown
  response_body: unknown
  auth_required: boolean
  related_features: string[]
}

export interface TechRisk {
  risk: string
  impact: 'high' | 'medium' | 'low' | string
  mitigation: string
}

export interface CodeScaffoldFile {
  path?: string
  purpose?: string
  skeleton?: string
}

export interface CodeScaffold {
  directory_structure: string | string[] | Record<string, unknown>
  key_files: Array<string | CodeScaffoldFile>
  dependencies: string[]
}

export type ArtifactKey = 'prd' | 'tech' | 'scaffold' | 'manual' | 'review' | 'raw'

export interface TechnicalDesign {
  architecture_overview: string
  architecture_style: string
  services: ServiceComponent[]
  db_schema: DBSchema
  api_endpoints: APIEndpoint[]
  tech_risks: TechRisk[]
  code_scaffold: CodeScaffold
}

export type ReviewTargetType = 'solution' | 'engineer' | 'none'

export interface ReviewIssue {
  category: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  description: string
  suggestion: string
  target: ReviewTargetType
}

export interface ReviewResult {
  overall_score: number
  prd_score: number
  tech_score: number
  issues: ReviewIssue[]
  suggestions: string[]
  passed: boolean
  reflow_target: ReviewTargetType
  summary: string
}

export type TaskStatus =
  | 'queued'
  | 'running'
  | 'waiting_human'
  | 'completed'
  | 'error'
  | 'paused'
  | 'cancelled'
  | 'pausing'
  | 'resuming'

export interface SteerHistoryItem { instruction_id: string; content: string; target_node: string; reentered_node?: string; status?: string; applied_at?: string | null; changed_areas?: string[]; artifact_changed?: boolean }

export interface TaskStatusResponse {
  task_id: string
  status: TaskStatus
  current_node: string
  reflow_count: number
  interrupt_info: unknown
  clarified_requirement: ClarifiedRequirement | null
  user_input: string
  review_result: ReviewResult | null
  prd_doc: PRDDocument | null
  technical_design: TechnicalDesign | null
  user_manual?: Record<string, unknown> | null
  metrics: Record<string, unknown> | null
  provider_profile_id?: string | null
  error_message?: string | null
  steer_history?: SteerHistoryItem[] | null
}

export interface CreateTaskRequest {
  user_input: string
  provider_profile_id?: string | null
}

export interface ProviderProfile {
  profile_id: string
  provider: string
  base_url: string
  model: string
  capabilities: Record<string, boolean>
  created_at?: string
  last_tested_at?: string | null
}

export interface ProviderPayload {
  provider: string
  base_url: string
  model: string
  api_key: string
}

export interface ProviderTestResponse {
  provider: string
  base_url: string
  model: string
  capabilities: Record<string, boolean>
  probe_errors: Record<string, string>
}

export interface ProviderModelsPayload {
  base_url?: string
  api_key?: string
  profile_id?: string | null
}

export interface ProviderModelsResponse {
  base_url: string
  models: string[]
}
export interface ChatMessage { message_id: string; task_id: string; role: 'user' | 'assistant' | 'system'; content: string; source: string; context_refs: string[]; created_at: string }

export interface CreateTaskResponse {
  task_id: string
  status: string
  message: string
  task_submit_latency_ms: number | null
}

export interface FeedbackRequest {
  feedback: string
  approved?: boolean | null
}

export interface FeedbackResponse {
  task_id: string
  status: string
  current_node: string
  message: string
}

export interface TaskResult {
  task_id: string
  deliverable: {
    clarified_requirement: ClarifiedRequirement | null
    prd_doc: PRDDocument | null
    technical_design: TechnicalDesign | null
    code_scaffold: CodeScaffold | null
    review_result: ReviewResult | null
    user_manual?: Record<string, unknown> | null
    steer_history?: SteerHistoryItem[]
    steer_change_summary?: string[]
  }
  exported_files: Record<string, string>
}

export interface TaskListItem {
  task_id: string
  user_input: string
  status: TaskStatus
}

export interface TaskStats {
  total: number
  completed: number
  running: number
  pending: number
  failed: number
  cancelled: number
  by_status: Record<string, number>
}

// SSE event types
export type SSEEventType =
  | 'node_start'
  | 'token'
  | 'node_end'
  | 'interrupt'
  | 'done'
  | 'error'
  | 'heartbeat'

export interface SSEEvent {
  type: SSEEventType
  node?: string
  content?: string
  data?: unknown
  status?: string
  message?: string
}
