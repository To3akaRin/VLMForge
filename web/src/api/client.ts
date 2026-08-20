import type {
  ApiEnvelope,
  DatasetSummary,
  DatasetValidationResult,
  ExperimentDetail,
  ExperimentSpec,
  CandidateSpec,
  PageData,
  ReportDetail,
  ReportExport,
  ReviewDecision,
  ReviewTask,
  RunDetail,
  RunEvent,
} from '@/types/api'

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly statusCode: number | null = null,
    public readonly requestId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: init?.body instanceof FormData
        ? init.headers
        : { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch (error) {
    throw new ApiError(error instanceof Error ? error.message : 'VLMForge API is unavailable')
  }

  const requestId = response.headers.get('X-Request-ID')
  let payload: ApiEnvelope<T> | null = null
  try {
    payload = (await response.json()) as ApiEnvelope<T>
  } catch {
    // The status-specific error below is more actionable than a JSON parser error.
  }

  if (!response.ok || !payload?.status) {
    throw new ApiError(payload?.msg ?? `Request failed with HTTP ${response.status}`, response.status, requestId)
  }
  return payload.data
}

export const api = {
  validateDataset(file: File) {
    const body = new FormData()
    body.append('file', file)
    return request<DatasetValidationResult>('/api/v1/datasets/validate', { method: 'POST', body })
  },
  importDataset(file: File) {
    const body = new FormData()
    body.append('file', file)
    return request<DatasetSummary>('/api/v1/datasets', { method: 'POST', body })
  },
  listDatasets() {
    return request<PageData<DatasetSummary>>('/api/v1/datasets?pageNo=1&pageSize=100')
  },
  deleteDataset(datasetId: string) {
    return request<{ deleted: boolean }>(`/api/v1/datasets/${encodeURIComponent(datasetId)}`, {
      method: 'DELETE',
    })
  },
  preflightCandidate(candidate: CandidateSpec, schema: Record<string, unknown> | null = null) {
    return request<{
      valid: boolean
      adapter: string
      model: string
      api_key_configured: boolean
      structured_output_mode: string
      unsupported_schema_keywords: string[]
      warnings: string[]
    }>('/api/v1/candidates/preflight', {
      method: 'POST',
      body: JSON.stringify({ candidate, schema }),
    })
  },
  createExperiment(spec: ExperimentSpec) {
    return request<ExperimentDetail>('/api/v1/experiments', {
      method: 'POST',
      body: JSON.stringify({ spec }),
    })
  },
  getExperiment(experimentId: string) {
    return request<ExperimentDetail>(`/api/v1/experiments/${encodeURIComponent(experimentId)}`)
  },
  createRun(experimentId: string) {
    return request<RunDetail>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/runs`, {
      method: 'POST',
      body: JSON.stringify({ idempotency_key: `web-${crypto.randomUUID()}` }),
    })
  },
  getRun(runId: string) {
    return request<RunDetail>(`/api/v1/runs/${encodeURIComponent(runId)}`)
  },
  cancelRun(runId: string) {
    return request<{ run_id: string; status: string; cancel_requested: boolean }>(
      `/api/v1/runs/${encodeURIComponent(runId)}/cancel`,
      { method: 'POST', body: JSON.stringify({}) },
    )
  },
  getReview(reviewId: string) {
    return request<ReviewTask>(`/api/v1/reviews/${encodeURIComponent(reviewId)}`)
  },
  submitReview(reviewId: string, decisions: ReviewDecision[]) {
    return request<{ run_id: string; accepted: number; resumed: boolean }>(
      `/api/v1/reviews/${encodeURIComponent(reviewId)}/submit`,
      { method: 'POST', body: JSON.stringify({ decisions }) },
    )
  },
  getReport(runId: string) {
    return request<ReportDetail>(`/api/v1/reports/${encodeURIComponent(runId)}?format=detail`)
  },
  exportReport(runId: string, format: ReportExport['format']) {
    return request<ReportExport>(
      `/api/v1/reports/${encodeURIComponent(runId)}?format=${encodeURIComponent(format)}`,
    )
  },
  startDemo() {
    return request<RunDetail>('/api/v1/demo', { method: 'POST', body: JSON.stringify({}) })
  },
}

export function subscribeRunEvents(
  runId: string,
  onEvent: (event: RunEvent) => void,
  onError?: () => void,
): () => void {
  const source = new EventSource(`${API_BASE}/api/v1/runs/${encodeURIComponent(runId)}/events`)
  const handle = (message: MessageEvent<string>) => {
    try {
      onEvent(JSON.parse(message.data) as RunEvent)
    } catch {
      // Ignore malformed events and keep the recoverable SSE connection alive.
    }
  }
  const eventNames = [
    'run.queued',
    'run.preflight',
    'run.running',
    'attempt.finished',
    'run.aggregated',
    'run.waiting_review',
    'run.report_published',
    'run.failed',
  ]
  eventNames.forEach((name) => source.addEventListener(name, handle as EventListener))
  source.onerror = () => onError?.()
  return () => source.close()
}

export function downloadReport(report: ReportExport): void {
  const blob = new Blob([report.content], { type: report.content_type })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = report.filename
  anchor.click()
  URL.revokeObjectURL(url)
}
