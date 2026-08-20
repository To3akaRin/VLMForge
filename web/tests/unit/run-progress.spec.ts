import { describe, expect, it } from 'vitest'

import { replayRun } from '@/api/replaySeed'
import type { RunDetail, RunEvent, RunStatus } from '@/types/api'
import { mergeRunProgress } from '@/utils/runProgress'

function runWith(status: RunStatus, completed: number, total: number): RunDetail {
  return { ...replayRun, status, progress_completed: completed, progress_total: total }
}

function eventWith(status: RunStatus, completed: number | null, total: number | null): RunEvent {
  return {
    event_id: 'event-1',
    run_id: replayRun.id,
    sequence: 1,
    event_type: 'run.status',
    status,
    node: null,
    candidate_id: null,
    case_id: null,
    progress_completed: completed,
    progress_total: total,
    timestamp: '2026-08-20T00:00:00Z',
    payload: {},
  }
}

describe('mergeRunProgress', () => {
  it('ignores replayed statuses and counters older than waiting review', () => {
    const current = runWith('waiting_review', 20, 20)
    const merged = mergeRunProgress(current, eventWith('queued', 0, 20))

    expect(merged.status).toBe('waiting_review')
    expect(merged.progress_completed).toBe(20)
    expect(merged.progress_total).toBe(20)
  })

  it('keeps progress monotonic while accepting a later terminal status', () => {
    const current = runWith('running', 13, 20)
    const merged = mergeRunProgress(current, eventWith('completed', 11, 18))

    expect(merged.status).toBe('completed')
    expect(merged.progress_completed).toBe(13)
    expect(merged.progress_total).toBe(20)
  })
})
