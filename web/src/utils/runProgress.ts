import type { RunDetail, RunEvent, RunStatus } from '@/types/api'

const STATUS_RANK: Record<RunStatus, number> = {
  draft: 0,
  queued: 1,
  preflight: 2,
  running: 3,
  aggregating: 4,
  waiting_review: 5,
  completed: 6,
  partial: 6,
  failed: 6,
  cancelled: 6,
}

type ProgressEvent = Pick<RunEvent, 'status' | 'progress_completed' | 'progress_total'>

/** Merge a replayable SSE event without allowing visible status or progress to move backwards. */
export function mergeRunProgress(run: RunDetail, event: ProgressEvent): RunDetail {
  const status = STATUS_RANK[event.status] < STATUS_RANK[run.status] ? run.status : event.status
  const progressCompleted = Math.max(run.progress_completed, event.progress_completed ?? 0)
  const progressTotal = Math.max(run.progress_total, event.progress_total ?? 0, progressCompleted)

  return {
    ...run,
    status,
    progress_completed: progressCompleted,
    progress_total: progressTotal,
  }
}
