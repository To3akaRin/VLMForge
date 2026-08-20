<script setup lang="ts">
import { computed } from 'vue'

import type { RunStatus } from '@/types/api'

const props = defineProps<{ status: RunStatus }>()

const label = computed(() => props.status.replace('_', ' '))
const classes = computed(() => {
  if (props.status === 'completed') return 'text-success'
  if (props.status === 'running' || props.status === 'preflight' || props.status === 'aggregating') {
    return 'text-primary'
  }
  if (props.status === 'waiting_review' || props.status === 'queued') return 'text-warning'
  if (props.status === 'failed' || props.status === 'cancelled') return 'text-danger'
  return 'text-muted'
})
const dotClasses = computed(() => {
  if (props.status === 'completed') return 'bg-success'
  if (props.status === 'running' || props.status === 'preflight' || props.status === 'aggregating') {
    return 'bg-primary'
  }
  if (props.status === 'waiting_review' || props.status === 'queued') return 'bg-warning'
  if (props.status === 'failed' || props.status === 'cancelled') return 'bg-danger'
  return 'bg-[#8B95A4]'
})
</script>

<template>
  <span class="status-label capitalize" :class="classes">
    <span class="status-dot" :class="dotClasses" />
    {{ label }}
  </span>
</template>
