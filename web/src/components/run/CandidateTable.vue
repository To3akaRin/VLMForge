<script setup lang="ts">
import { Circle } from '@lucide/vue'

import type { CandidateMetrics } from '@/types/api'

defineProps<{ candidates: CandidateMetrics[]; selectedId?: string | null }>()
defineEmits<{ select: [candidateId: string] }>()

const colors: Record<string, string> = {
  'vision-flash': '#159455',
  'vision-pro': '#0B5CFF',
  'local-vlm': '#8A3FD0',
  balanced: '#159455',
  'cheap-invalid': '#D9363E',
}

function metricClass(value: number, threshold: number): string {
  return value >= threshold ? 'text-success' : 'text-danger'
}
</script>

<template>
  <div class="table-scroll">
    <table class="data-table min-w-[860px]">
      <thead>
        <tr>
          <th class="w-10" />
          <th>Candidate</th>
          <th>Quality ↑</th>
          <th>Schema pass ↑</th>
          <th>Critical rules ↑</th>
          <th>P95 latency ↓</th>
          <th>Cost / success ↓</th>
          <th>Coverage ↑</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="item in candidates"
          :key="item.candidate_id"
          class="cursor-pointer"
          :class="selectedId === item.candidate_id ? 'bg-[#EDF3FF]' : ''"
          @click="$emit('select', item.candidate_id)"
        >
          <td>
            <span class="flex h-4 w-4 items-center justify-center rounded-full border" :class="selectedId === item.candidate_id ? 'border-primary' : 'border-[#AAB2BF]'">
              <span v-if="selectedId === item.candidate_id" class="h-2 w-2 rounded-full bg-primary" />
            </span>
          </td>
          <td>
            <div class="flex items-center gap-2 font-semibold">
              <Circle :size="9" :fill="colors[item.candidate_id] ?? '#5D6675'" :color="colors[item.candidate_id] ?? '#5D6675'" />
              {{ item.name ?? item.candidate_id }}
            </div>
            <div v-if="!item.eligible" class="mt-1 max-w-56 truncate text-[11px] text-danger" :title="item.rejection_reasons.join('; ')">
              {{ item.rejection_reasons.join(' · ') }}
            </div>
          </td>
          <td :class="metricClass(item.quality, 0.9)" class="font-mono font-semibold">{{ item.quality.toFixed(3) }}</td>
          <td :class="metricClass(item.schema_pass_rate, 0.9)" class="font-mono font-semibold">{{ item.schema_pass_rate.toFixed(3) }}</td>
          <td :class="metricClass(item.critical_rule_pass_rate, 0.9)" class="font-mono font-semibold">{{ item.critical_rule_pass_rate.toFixed(3) }}</td>
          <td class="font-mono" :class="(item.p95_latency_ms ?? Infinity) <= 2000 ? 'text-success' : 'text-danger'">{{ item.p95_latency_ms == null ? 'unknown' : `${Math.round(item.p95_latency_ms).toLocaleString()} ms` }}</td>
          <td class="font-mono" :class="item.cost_per_success_usd == null ? 'text-warning' : item.cost_per_success_usd <= 0.1 ? 'text-success' : 'text-danger'">{{ item.cost_per_success_usd == null ? 'unknown' : `$${item.cost_per_success_usd.toFixed(4)}` }}</td>
          <td :class="metricClass(item.coverage, 0.85)" class="font-mono font-semibold">{{ item.coverage.toFixed(3) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
