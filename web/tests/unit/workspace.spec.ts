import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import { useWorkspaceStore } from '@/stores/workspace'

describe('workspace store', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    setActivePinia(createPinia())
  })

  it('activates the explicit Replay seed as a complete workspace', () => {
    const store = useWorkspaceStore()
    const run = store.activateReplayMode()

    expect(store.replayMode).toBe(true)
    expect(store.datasets).toHaveLength(1)
    expect(store.experiments).toHaveLength(1)
    expect(store.runs).toHaveLength(1)
    expect(store.reviews).toHaveLength(1)
    expect(run.summary.decision_report?.recommended_candidate_id).toBe('vision-flash')
  })

  it('deduplicates updated runs by id', () => {
    const store = useWorkspaceStore()
    const run = store.activateReplayMode()
    store.rememberRun({ ...run, status: 'partial' })

    expect(store.runs).toHaveLength(1)
    expect(store.runs[0]?.status).toBe('partial')
  })
})
