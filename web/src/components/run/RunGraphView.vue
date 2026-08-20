<script setup lang="ts">
import { computed } from 'vue'

import { Check, CirclePause, LoaderCircle, Minus } from '@lucide/vue'

import type { RunDetail } from '@/types/api'

const props = defineProps<{ run: RunDetail }>()

type StageState = 'done' | 'active' | 'pending' | 'skipped'

interface Stage {
  key: string
  label: string
  detail: string
  state: StageState
}

const experiment = computed(() => props.run.snapshot.experiment as Record<string, any> | undefined)
const candidateCount = computed(() => {
  const candidates = experiment.value?.candidates
  return Array.isArray(candidates) ? candidates.length : 0
})
const warmupTotal = computed(() => {
  const perCandidate = Number(experiment.value?.protocol?.warmup_requests_per_candidate ?? 0)
  return candidateCount.value * perCandidate
})
const humanReview = computed(() => Boolean(experiment.value?.human_review))

const stages = computed<Stage[]>(() => {
  const status = props.run.status
  const terminal = ['completed', 'partial'].includes(status)
  const afterAggregation = ['waiting_review', 'completed', 'partial'].includes(status)
  const executing = status === 'running'
  const warmupDone = afterAggregation || terminal || (executing && props.run.progress_completed >= warmupTotal.value)
  const scoredDone = afterAggregation || terminal
  const reviewState: StageState = !humanReview.value
    ? 'skipped'
    : status === 'waiting_review'
      ? 'active'
      : terminal
        ? 'done'
        : 'pending'

  return [
    {
      key: 'load',
      label: 'Load snapshot',
      detail: 'Frozen IDs + hashes',
      state: status === 'draft' || status === 'queued' ? 'active' : 'done',
    },
    {
      key: 'preflight',
      label: 'Capability preflight',
      detail: 'Schema + parameters',
      state: status === 'preflight' ? 'active' : status === 'draft' || status === 'queued' ? 'pending' : 'done',
    },
    {
      key: 'warmup',
      label: 'Send warm-ups',
      detail: `${warmupTotal.value} unscored attempt${warmupTotal.value === 1 ? '' : 's'}`,
      state: warmupDone ? 'done' : executing ? 'active' : 'pending',
    },
    {
      key: 'scored',
      label: 'Send scored matrix',
      detail: `${props.run.progress_completed} / ${props.run.progress_total} persisted`,
      state: scoredDone ? 'done' : executing && warmupDone ? 'active' : 'pending',
    },
    {
      key: 'aggregate',
      label: 'Aggregate metrics',
      detail: 'Deterministic + bootstrap CI',
      state: afterAggregation ? 'done' : status === 'aggregating' ? 'active' : 'pending',
    },
    {
      key: 'review',
      label: 'Anonymous review',
      detail: humanReview.value ? 'interrupt / Command resume' : 'Disabled in snapshot',
      state: reviewState,
    },
    {
      key: 'gates',
      label: 'Apply hard gates',
      detail: 'Schema · rules · P95 · budget',
      state: terminal ? 'done' : status === 'aggregating' && reviewState !== 'active' ? 'active' : 'pending',
    },
    {
      key: 'report',
      label: 'Pareto + report',
      detail: 'Explain recommendation',
      state: terminal ? 'done' : 'pending',
    },
  ]
})

function stateLabel(state: StageState): string {
  if (state === 'done') return 'Completed'
  if (state === 'active') return 'Current'
  if (state === 'skipped') return 'Skipped'
  return 'Pending'
}
</script>

<template>
  <section class="px-6 py-5 lg:px-8" data-testid="graph-view">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 class="text-base font-semibold">LangGraph execution</h2>
        <p class="mt-1 text-xs text-muted">Checkpoint thread: <span class="font-mono">{{ run.id }}</span></p>
      </div>
      <p class="text-xs text-muted">State contains IDs and summaries only; artifacts remain outside checkpoints.</p>
    </div>

    <div class="mt-6 overflow-x-auto pb-3">
      <ol class="flex min-w-[1220px] items-stretch" aria-label="LangGraph run stages">
        <li v-for="(stage, index) in stages" :key="stage.key" class="flex min-w-0 flex-1 items-center">
          <article
            class="min-h-[118px] min-w-[136px] flex-1 border p-3"
            :class="{
              'border-[#B7DFC7] bg-[#F4FBF7]': stage.state === 'done',
              'border-primary bg-[#F3F7FF] shadow-focus': stage.state === 'active',
              'border-line bg-white': stage.state === 'pending',
              'border-dashed border-[#BFC6D1] bg-canvas': stage.state === 'skipped',
            }"
          >
            <div class="flex items-center justify-between gap-2">
              <span
                class="flex h-6 w-6 items-center justify-center rounded-full border"
                :class="stage.state === 'done' ? 'border-success bg-success text-white' : stage.state === 'active' ? 'border-primary text-primary' : 'border-[#AAB3B0] text-muted'"
              >
                <Check v-if="stage.state === 'done'" :size="14" :stroke-width="2.2" />
                <LoaderCircle v-else-if="stage.state === 'active'" :size="14" :stroke-width="2" class="animate-spin" />
                <Minus v-else-if="stage.state === 'skipped'" :size="14" :stroke-width="2" />
                <span v-else class="h-1.5 w-1.5 rounded-full bg-[#9AA3B0]" />
              </span>
              <span class="font-mono text-[10px] uppercase tracking-wide text-muted">{{ stateLabel(stage.state) }}</span>
            </div>
            <h3 class="mt-3 text-xs font-semibold">{{ stage.label }}</h3>
            <p class="mt-1 text-[11px] leading-4 text-muted">{{ stage.detail }}</p>
          </article>
          <span v-if="index < stages.length - 1" class="h-px w-4 shrink-0 bg-[#AEB6C3]" aria-hidden="true" />
        </li>
      </ol>
    </div>

    <div class="mt-7 grid gap-5 border-y border-line py-5 lg:grid-cols-[220px_minmax(0,1fr)]">
      <div>
        <div class="flex items-center gap-2 text-sm font-semibold"><CirclePause :size="18" :stroke-width="1.75" /> Attempt subgraph</div>
        <p class="mt-2 text-xs leading-5 text-muted">Every fan-out branch uses the same idempotent, resumable node chain.</p>
      </div>
      <ol class="grid gap-2 text-xs sm:grid-cols-4 lg:grid-cols-7" aria-label="Attempt subgraph stages">
        <li v-for="node in ['prepare', 'invoke', 'parse', 'schema', 'rules', 'judge', 'persist']" :key="node" class="border border-line bg-white px-3 py-3 text-center font-mono">
          {{ node }}
        </li>
      </ol>
    </div>

    <div class="mt-6 grid gap-4 sm:grid-cols-3">
      <div class="border border-line p-4"><div class="font-mono text-xl font-semibold">{{ run.progress_completed }} / {{ run.progress_total }}</div><div class="mt-1 text-xs text-muted">Attempt IDs persisted</div></div>
      <div class="border border-line p-4"><div class="font-mono text-xl font-semibold">{{ candidateCount }}</div><div class="mt-1 text-xs text-muted">Frozen candidates</div></div>
      <div class="border border-line p-4"><div class="font-mono text-xl font-semibold capitalize">{{ run.status.replace('_', ' ') }}</div><div class="mt-1 text-xs text-muted">Current durable run status</div></div>
    </div>
  </section>
</template>
