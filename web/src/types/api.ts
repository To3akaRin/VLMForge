export type RunStatus =
  | 'draft'
  | 'queued'
  | 'preflight'
  | 'running'
  | 'waiting_review'
  | 'aggregating'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'cancelled'

export type CostSource = 'actual' | 'estimated' | 'unknown'

export interface ApiEnvelope<T> {
  code: number
  status: boolean
  msg: string
  data: T
}

export interface PageData<T> {
  pageNo: number
  pageSize: number
  total: number
  list: T[]
}

export interface DatasetManifest {
  schema_version: 1
  name: string
  version: string
  description: string
  prompt_path: string
  schema_path: string
  rules_path: string | null
  cases_path: string
  image_preprocessing_version: string
}

export interface DatasetSummary {
  id: string
  name: string
  version: string
  description: string
  digest: string
  case_count: number
  created_at: string
}

export interface DatasetValidationResult {
  valid: boolean
  manifest: DatasetManifest
  digest: string
  case_count: number
  image_count: number
  warnings: string[]
}

export type AdapterKind = 'openrouter' | 'openai_compatible' | 'replay'
export type StructuredOutputStrategy = 'native_only' | 'native_preferred' | 'prompt_only'
export type DecisionObjective = 'cost' | 'latency' | 'quality'

export interface CandidateSpec {
  id: string
  name: string
  adapter: AdapterKind
  model: string
  base_url?: string | null
  api_key_env?: string | null
  provider_order: string[]
  parameters: Record<string, unknown>
  structured_output: StructuredOutputStrategy
  data_collection: 'allow' | 'deny'
  disable_cache: boolean
  allow_fallbacks: boolean
  timeout_seconds: number
  concurrency: number
  pricing_override?: {
    prompt_per_token_usd?: number | null
    completion_per_token_usd?: number | null
    per_request_usd?: number | null
    per_image_usd?: number | null
  } | null
}

export interface ExperimentSpec {
  schema_version: 1
  name: string
  dataset_id: string
  candidates: CandidateSpec[]
  protocol: {
    repeats_per_case: number
    warmup_requests_per_candidate: number
    concurrency_per_candidate: number
    random_seed: number
  }
  decision: {
    gates: {
      min_schema_pass_rate: number | null
      min_critical_rule_pass_rate: number | null
      min_coverage: number | null
      max_p95_latency_ms: number | null
      max_cost_per_success_usd: number | null
    }
    objective: DecisionObjective
    tie_breakers: DecisionObjective[]
  }
  human_review: boolean
}

export interface ExperimentDetail {
  id: string
  name: string
  dataset_id: string
  candidate_count: number
  human_review: boolean
  created_at: string
  spec: ExperimentSpec
}

export interface CandidateMetrics {
  candidate_id: string
  name?: string
  quality: number
  quality_ci_low: number
  quality_ci_high: number
  schema_pass_rate: number
  critical_rule_pass_rate: number
  coverage: number
  p50_latency_ms: number | null
  p95_latency_ms: number | null
  cost_per_success_usd: number | null
  cost_source: CostSource
  eligible: boolean
  pareto: boolean
  rejection_reasons: string[]
}

export interface RunDetail {
  id: string
  experiment_id: string
  status: RunStatus
  cancelled: boolean
  progress_completed: number
  progress_total: number
  error_summary: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  snapshot: Record<string, any>
  summary: {
    candidate_metrics?: CandidateMetrics[]
    gated_metrics?: CandidateMetrics[]
    decision_report?: DecisionReport
    progress_completed?: number
    progress_total?: number
    failures?: FailureCase[]
    cases?: CaseResult[]
    review_id?: string
    [key: string]: unknown
  }
}

export interface DecisionReport {
  run_id: string
  generated_at: string
  candidates: CandidateMetrics[]
  recommended_candidate_id: string | null
  recommendation_reason: string | null
  report_digest: string
}

export interface RunEvent {
  event_id: string
  run_id: string
  sequence: number
  event_type: string
  status: RunStatus
  node: string | null
  candidate_id: string | null
  case_id: string | null
  progress_completed: number | null
  progress_total: number | null
  timestamp: string
  payload: Record<string, unknown>
}

export interface FailureCase {
  id: string
  case_id: string
  candidate_id: string
  candidate_name: string
  failure_type: string
  attempt: number
  timestamp: string
  image_url: string
  output: Record<string, unknown>
  rule_id?: string
  rule?: string
  expected?: string[]
  actual?: string
}

export interface CaseResult {
  case_id: string
  candidate_id: string
  status: 'passed' | 'failed' | 'uncertain'
  schema_passed: boolean
  critical_rules_passed: boolean
  latency_ms: number
  cost_usd: number | null
}

export interface ReviewTask {
  id: string
  review_key: string
  status: string
  prompt: Record<string, any>
  response: Record<string, any> | null
  created_at: string
  completed_at: string | null
}

export interface ReviewDecision {
  case_id: string
  winner_option_id: string
  note: string | null
}

export interface ReviewOption {
  option_id: string
  output: Record<string, unknown>
}

export interface ReviewCase {
  case_id: string
  options: ReviewOption[]
  image_url?: string
}

export interface ReportDetail {
  id: string
  run_id: string
  report_digest: string
  decision: DecisionReport
  formats: string[]
  created_at: string
}

export interface ReportExport {
  format: 'json' | 'markdown' | 'html' | 'csv'
  content_type: string
  filename: string
  content: string
}
