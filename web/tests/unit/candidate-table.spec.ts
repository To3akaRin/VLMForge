import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import { replayRun } from '@/api/replaySeed'
import CandidateTable from '@/components/run/CandidateTable.vue'

describe('CandidateTable', () => {
  it('renders deterministic metrics and emits selection', async () => {
    const candidates = replayRun.summary.decision_report!.candidates
    const wrapper = mount(CandidateTable, { props: { candidates, selectedId: 'vision-flash' } })

    expect(wrapper.text()).toContain('vision-flash')
    expect(wrapper.text()).toContain('$0.0061')
    await wrapper.findAll('tbody tr')[1]!.trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual(['vision-pro'])
  })
})
