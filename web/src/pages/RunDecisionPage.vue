<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileWarning,
  GitBranch,
  List,
  RefreshCw,
  Scale,
  SlidersHorizontal,
  Users,
  X,
} from '@lucide/vue'

import { ApiError, api, downloadReport, subscribeRunEvents } from '@/api/client'
import { replayRun } from '@/api/replaySeed'
import CandidateTable from '@/components/run/CandidateTable.vue'
import FailureInspector from '@/components/run/FailureInspector.vue'
import ParetoChart from '@/components/run/ParetoChart.vue'
import RunGraphView from '@/components/run/RunGraphView.vue'
import StatusLabel from '@/components/StatusLabel.vue'
import { useWorkspaceStore } from '@/stores/workspace'
import type { CandidateMetrics, FailureCase, ReportExport, RunDetail, RunEvent } from '@/types/api'
import { mergeRunProgress } from '@/utils/runProgress'

const props = defineProps<{ runId: string }>()
const queryClient = useQueryClient()
const store = useWorkspaceStore()
const activeTab = ref<'decision' | 'candidates' | 'cases' | 'graph' | 'failures'>('decision')
const selectedCandidate = ref<string | null>(null)
const selectedFailureIndex = ref(0)
const inspectorOpen = ref(false)
const exportFormat = ref<ReportExport['format']>('html')
let unsubscribe: (() => void) | null = null

const runQuery = useQuery({
  queryKey: ['run', props.runId],
  queryFn: async () => {
    try {
      return await api.getRun(props.runId)
    } catch (error) {
      if (error instanceof ApiError && error.statusCode === null && props.runId === replayRun.id) {
        return store.activateReplayMode()
      }
      throw error
    }
  },
  refetchInterval: (query) => {
    const status = (query.state.data as RunDetail | undefined)?.status
    return status && ['completed', 'partial', 'failed', 'cancelled'].includes(status) ? false : 2500
  },
})

const run = computed(() => runQuery.data.value ?? null)
const metrics = computed<CandidateMetrics[]>(() => {
  const summary = run.value?.summary
  return summary?.decision_report?.candidates ?? summary?.gated_metrics ?? summary?.candidate_metrics ?? []
})
const decision = computed(() => run.value?.summary.decision_report ?? null)
const recommendationReason = computed(() => {
  const report = decision.value
  if (!report?.recommendation_reason || !report.recommended_candidate_id) return ''
  return report.recommendation_reason.replace(
    `candidate=${report.recommended_candidate_id}, `,
    '',
  )
})
const failures = computed<FailureCase[]>(() => run.value?.summary.failures ?? [])
const cases = computed(() => run.value?.summary.cases ?? [])
const selectedFailure = computed(() => failures.value[selectedFailureIndex.value] ?? null)
const progress = computed(() => {
  const completed = run.value?.progress_completed ?? 0
  const total = run.value?.progress_total ?? 0
  return total ? Math.min(100, (completed / total) * 100) : 0
})
const terminal = computed(() =>
  run.value ? ['completed', 'partial', 'failed', 'cancelled'].includes(run.value.status) : false,
)
const reviewId = computed(() => {
  const value = run.value?.summary.review_id
  return typeof value === 'string' && value ? value : null
})
const runName = computed(() => {
  const snapshot = run.value?.snapshot as { experiment?: { name?: string } } | undefined
  return snapshot?.experiment?.name ?? 'Retail Product Extraction'
})

const cancelMutation = useMutation({
  mutationFn: () => api.cancelRun(props.runId),
  onSuccess: async () => {
    store.showNotice('Cancellation request recorded; in-flight attempts may finish.')
    await runQuery.refetch()
  },
})

const exportMutation = useMutation({
  mutationFn: async () => {
    try {
      return await api.exportReport(props.runId, exportFormat.value)
    } catch (error) {
      if (error instanceof ApiError && error.statusCode === null && props.runId === replayRun.id) {
        return buildReplayExport(exportFormat.value)
      }
      throw error
    }
  },
  onSuccess: (report) => downloadReport(report),
})

function buildReplayExport(format: ReportExport['format']): ReportExport {
  const report = decision.value ?? replayRun.summary.decision_report!
  const json = JSON.stringify(report, null, 2)
  const contentByFormat: Record<ReportExport['format'], string> = {
    json,
    markdown: `# VLMForge Decision Report\n\nRecommended: **${report.recommended_candidate_id}**\n\n${report.recommendation_reason}\n`,
    html: `<!doctype html><meta charset="utf-8"><title>VLMForge Report</title><h1>VLMForge Decision Report</h1><p>Recommended: <strong>${report.recommended_candidate_id}</strong></p><p>${report.recommendation_reason}</p>`,
    csv: `candidate_id,quality,p95_latency_ms,cost_per_success_usd,eligible,pareto\n${report.candidates.map((item) => [item.candidate_id, item.quality, item.p95_latency_ms, item.cost_per_success_usd, item.eligible, item.pareto].join(',')).join('\n')}`,
  }
  const extension = format === 'markdown' ? 'md' : format
  const contentType: Record<ReportExport['format'], string> = {
    json: 'application/json;charset=utf-8',
    markdown: 'text/markdown;charset=utf-8',
    html: 'text/html;charset=utf-8',
    csv: 'text/csv;charset=utf-8',
  }
  return { format, content_type: contentType[format], filename: `vlmforge-${props.runId}.${extension}`, content: contentByFormat[format] }
}

function openFailure(index: number): void {
  selectedFailureIndex.value = index
  inspectorOpen.value = true
}

function updateRunFromEvent(event: RunEvent): void {
  if (!run.value) return
  const updated = mergeRunProgress(run.value, event)
  queryClient.setQueryData(['run', props.runId], updated)
  if (['completed', 'partial', 'failed', 'cancelled'].includes(updated.status)) {
    unsubscribe?.()
    unsubscribe = null
    void runQuery.refetch()
  } else if (event.status === 'waiting_review') {
    void runQuery.refetch()
  }
}

watch(
  run,
  (value) => {
    if (!value) return
    store.rememberRun(value)
    selectedCandidate.value ??= value.summary.decision_report?.recommended_candidate_id ?? metrics.value[0]?.candidate_id ?? null
    if (['completed', 'partial', 'failed', 'cancelled'].includes(value.status)) {
      unsubscribe?.()
      unsubscribe = null
    }
  },
  { immediate: true },
)

watch(
  () => run.value?.id,
  (runId) => {
    unsubscribe?.()
    unsubscribe = null
    const value = run.value
    if (!runId || !value || store.replayMode || ['completed', 'partial', 'failed', 'cancelled'].includes(value.status)) return
    unsubscribe = subscribeRunEvents(runId, updateRunFromEvent, () => undefined)
  },
  { immediate: true },
)

onBeforeUnmount(() => unsubscribe?.())
</script>

<template>
  <div class="page max-w-none">
    <header class="border-b border-line px-6 py-5 lg:px-8">
      <div class="breadcrumb"><span>Runs</span><span>/</span><span class="text-ink">{{ run?.id ?? runId }}</span></div>
      <div class="flex flex-wrap items-center justify-between gap-4">
        <h1 class="page-title">{{ runName }}</h1>
        <div class="flex flex-wrap items-center gap-3">
          <button v-if="run && !terminal" type="button" class="danger-button" :disabled="cancelMutation.isPending.value" @click="cancelMutation.mutate()"><X :size="17" :stroke-width="1.75" /> Cancel run</button>
          <div class="flex items-center">
            <select v-model="exportFormat" class="select h-10 w-[116px] rounded-r-none border-r-0" aria-label="Report format"><option value="html">HTML</option><option value="markdown">Markdown</option><option value="json">JSON</option><option value="csv">CSV</option></select>
            <button type="button" class="secondary-button rounded-l-none" :disabled="!decision || exportMutation.isPending.value" @click="exportMutation.mutate()"><Download :size="17" :stroke-width="1.75" /> Export report</button>
          </div>
        </div>
      </div>
    </header>

    <div v-if="run" class="flex min-h-[52px] flex-wrap items-center gap-x-7 gap-y-2 border-b border-line px-6 py-3 text-xs lg:px-8">
      <StatusLabel :status="run.status" />
      <RouterLink
        v-if="run.status === 'waiting_review' && reviewId"
        :to="`/reviews/${reviewId}?run=${run.id}`"
        class="primary-button h-8 px-3 text-xs"
        data-testid="open-blind-review"
      >
        Open blind review
      </RouterLink>
      <div class="h-2 min-w-[180px] flex-1 overflow-hidden rounded-full bg-[#E8EBF0]"><div class="h-full bg-primary transition-[width]" :style="{ width: `${progress}%` }" /></div>
      <span class="font-mono text-muted">{{ run.progress_completed }} / {{ run.progress_total }} attempts</span>
      <span class="text-muted">{{ run.started_at ? `Started ${new Date(run.started_at).toLocaleTimeString()}` : 'Waiting to start' }}</span>
      <button type="button" class="inline-flex items-center gap-1.5 font-semibold text-primary" :disabled="runQuery.isFetching.value" @click="runQuery.refetch()"><RefreshCw :size="14" :stroke-width="1.75" :class="runQuery.isFetching.value ? 'animate-spin' : ''" /> Refresh</button>
    </div>

    <div v-if="runQuery.isError.value" class="m-6 flex items-start gap-3 border border-[#F0C5C7] bg-[#FFF7F7] p-4 text-sm text-danger" role="alert"><AlertTriangle :size="18" class="shrink-0" />{{ runQuery.error.value?.message }}</div>

    <div v-else-if="run" class="relative grid min-h-[calc(100vh-213px)] grid-cols-1" :class="activeTab === 'graph' ? '' : '2xl:grid-cols-[minmax(0,1fr)_420px]'">
      <section class="min-w-0 2xl:border-r 2xl:border-line">
        <div class="overflow-x-auto">
          <nav class="tab-list" aria-label="Run views">
            <button type="button" class="tab-button" :class="activeTab === 'decision' ? 'tab-button-active' : ''" @click="activeTab = 'decision'"><Scale :size="18" :stroke-width="1.75" /> Decision</button>
            <button type="button" class="tab-button" :class="activeTab === 'candidates' ? 'tab-button-active' : ''" @click="activeTab = 'candidates'"><Users :size="18" :stroke-width="1.75" /> Candidates</button>
            <button type="button" class="tab-button" :class="activeTab === 'cases' ? 'tab-button-active' : ''" @click="activeTab = 'cases'"><List :size="18" :stroke-width="1.75" /> Cases</button>
            <button type="button" class="tab-button" :class="activeTab === 'graph' ? 'tab-button-active' : ''" @click="activeTab = 'graph'"><GitBranch :size="18" :stroke-width="1.75" /> Graph</button>
            <button type="button" class="tab-button" :class="activeTab === 'failures' ? 'tab-button-active' : ''" @click="activeTab = 'failures'"><FileWarning :size="18" :stroke-width="1.75" /> Failures <span class="font-mono text-[11px]">{{ failures.length }}</span></button>
          </nav>
        </div>

        <div v-if="activeTab === 'decision'" class="px-6 py-5 lg:px-8" data-testid="decision-view">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <h2 class="text-base font-semibold">Quality · Cost · Latency Pareto</h2>
            <div class="flex items-center gap-2 text-xs text-muted"><SlidersHorizontal :size="15" :stroke-width="1.75" /> Bubble size = P95 latency</div>
          </div>
          <div v-if="metrics.length" class="mt-3 overflow-x-auto"><ParetoChart :candidates="metrics" /></div>
          <div v-else class="mt-5 flex min-h-72 items-center justify-center border-y border-line text-sm text-muted">Metrics appear after automatic aggregation.</div>

          <div v-if="decision?.recommended_candidate_id" class="mt-4 flex items-start gap-3 border border-[#BFE1CD] bg-[#F4FBF7] px-4 py-3 text-sm" data-testid="recommendation">
            <CheckCircle2 :size="20" :stroke-width="1.75" class="mt-0.5 shrink-0 text-success" />
            <p><strong class="text-success">{{ decision.recommended_candidate_id }}</strong> {{ recommendationReason }}</p>
          </div>
          <CandidateTable v-if="metrics.length" class="mt-4" :candidates="metrics" :selected-id="selectedCandidate" @select="selectedCandidate = $event" />
        </div>

        <div v-else-if="activeTab === 'candidates'" class="px-6 py-5 lg:px-8">
          <h2 class="mb-4 text-base font-semibold">Candidate metrics</h2>
          <CandidateTable v-if="metrics.length" :candidates="metrics" :selected-id="selectedCandidate" @select="selectedCandidate = $event" />
          <p v-else class="py-16 text-center text-sm text-muted">No candidate metrics yet.</p>
        </div>

        <div v-else-if="activeTab === 'cases'" class="px-6 py-5 lg:px-8">
          <h2 class="mb-4 text-base font-semibold">Scored cases</h2>
          <div v-if="cases.length" class="table-scroll"><table class="data-table"><thead><tr><th>Case</th><th>Candidate</th><th>Status</th><th>Schema</th><th>Critical rules</th><th>Latency</th><th>Cost</th></tr></thead><tbody><tr v-for="item in cases" :key="`${item.case_id}-${item.candidate_id}`"><td class="font-mono">{{ item.case_id }}</td><td>{{ item.candidate_id }}</td><td :class="item.status === 'passed' ? 'text-success' : 'text-danger'" class="font-semibold capitalize">{{ item.status }}</td><td>{{ item.schema_passed ? 'Pass' : 'Fail' }}</td><td>{{ item.critical_rules_passed ? 'Pass' : 'Fail' }}</td><td class="font-mono">{{ item.latency_ms }} ms</td><td class="font-mono">{{ item.cost_usd == null ? 'unknown' : `$${item.cost_usd}` }}</td></tr></tbody></table></div>
          <p v-else class="py-16 text-center text-sm text-muted">Per-case summaries are not exposed for this run.</p>
        </div>

        <RunGraphView v-else-if="activeTab === 'graph'" :run="run" />

        <div v-else class="px-6 py-5 lg:px-8">
          <h2 class="mb-4 text-base font-semibold">Failure gallery</h2>
          <div v-if="failures.length" class="table-scroll"><table class="data-table"><thead><tr><th>Case</th><th>Candidate</th><th>Failure</th><th>Attempt</th><th>Observed</th></tr></thead><tbody><tr v-for="(failure, index) in failures" :key="failure.id" class="cursor-pointer" @click="openFailure(index)"><td class="font-mono">{{ failure.case_id }}</td><td>{{ failure.candidate_name }}</td><td><span class="bg-[#FFF0F0] px-2 py-1 text-danger">{{ failure.failure_type }}</span></td><td class="font-mono">{{ failure.attempt }}</td><td>{{ new Date(failure.timestamp).toLocaleString() }}</td></tr></tbody></table></div>
          <p v-else class="py-16 text-center text-sm text-muted">No detailed failures are present in the run summary.</p>
        </div>
      </section>

      <div v-if="activeTab !== 'graph'" class="hidden min-h-0 2xl:block"><FailureInspector :failure="selectedFailure" :index="selectedFailureIndex" :total="failures.length" @previous="selectedFailureIndex -= 1" @next="selectedFailureIndex += 1" /></div>

      <div v-if="inspectorOpen" class="fixed inset-0 z-50 bg-sidebar/40 2xl:hidden" @click.self="inspectorOpen = false">
        <div class="absolute inset-y-0 right-0 w-full max-w-[440px] shadow-overlay"><FailureInspector :failure="selectedFailure" :index="selectedFailureIndex" :total="failures.length" closable @close="inspectorOpen = false" @previous="selectedFailureIndex -= 1" @next="selectedFailureIndex += 1" /></div>
      </div>
    </div>

    <div v-else-if="runQuery.isLoading.value" class="flex min-h-[500px] items-center justify-center text-sm text-muted"><RefreshCw :size="18" class="mr-2 animate-spin" /> Loading run…</div>
  </div>
</template>
