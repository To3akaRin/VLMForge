import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import JsonDiff from '@/components/review/JsonDiff.vue'

describe('JsonDiff', () => {
  it('highlights lines that differ from the anonymous peer output', () => {
    const wrapper = mount(JsonDiff, {
      props: {
        label: 'Output A',
        value: { color: 'NAVY BLUE', size: 'M' },
        compare: { color: 'Navy', size: 'M' },
        tone: 'remove',
      },
    })

    expect(wrapper.text()).toContain('Output A')
    expect(wrapper.text()).toContain('NAVY BLUE')
    expect(wrapper.find('.bg-\\[\\#FFF0F0\\]').exists()).toBe(true)
  })
})
