<script setup lang="ts">
import { ref } from 'vue'

import { useMutation } from '@tanstack/vue-query'
import { ArrowRight, Download, FileChartColumn, TriangleAlert } from '@lucide/vue'

import { ApiError, api, downloadReport } from '@/api/client'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useWorkspaceStore } from '@/stores/workspace'
import type { ReportExport, RunDetail } from '@/types/api'

const store = useWorkspaceStore()
const selectedFormat = ref<Record<string, ReportExport['format']>>({})
const error = ref<string | null>(null)

function replayExport(run: RunDetail, format: ReportExport['format']): ReportExport {
  const decision = run.summary.decision_report
  const json = JSON.stringify(decision, null, 2)
  const data: Record<ReportExport['format'], string> = {
    json,
    markdown: `# VLMForge Decision Report\n\nRecommended: **${decision?.recommended_candidate_id ?? 'none'}**\n\n${decision?.recommendation_reason ?? ''}\n`,
    html: `<!doctype html><meta charset="utf-8"><title>VLMForge Report</title><h1>VLMForge Decision Report</h1><p>Recommended: <strong>${decision?.recommended_candidate_id ?? 'none'}</strong></p>`,
    csv: `candidate_id,quality,p95_latency_ms,cost_per_success_usd\n${(decision?.candidates ?? []).map((item) => `${item.candidate_id},${item.quality},${item.p95_latency_ms},${item.cost_per_success_usd}`).join('\n')}`,
  }
  const types: Record<ReportExport['format'], string> = {
    json: 'application/json;charset=utf-8', markdown: 'text/markdown;charset=utf-8', html: 'text/html;charset=utf-8', csv: 'text/csv;charset=utf-8',
  }
  return { format, content_type: types[format], filename: `vlmforge-${run.id}.${format === 'markdown' ? 'md' : format}`, content: data[format] }
}

const exportMutation = useMutation({
  mutationFn: async ({ run, format }: { run: RunDetail; format: ReportExport['format'] }) => {
    try {
      return await api.exportReport(run.id, format)
    } catch (caught) {
      if (caught instanceof ApiError && caught.statusCode === null && store.replayMode) return replayExport(run, format)
      throw caught
    }
  },
  onSuccess: (report) => {
    error.value = null
    downloadReport(report)
  },
  onError: (caught) => {
    error.value = caught instanceof Error ? caught.message : 'Report export failed.'
  },
})

function exportRun(run: RunDetail): void {
  exportMutation.mutate({ run, format: selectedFormat.value[run.id] ?? 'html' })
}
</script>

<template>
  <div class="page">
    <PageHeader title="Reports" subtitle="Decision artifacts preserve gates, eligibility, Pareto status, and data provenance." />
    <section class="px-6 py-7 lg:px-8">
      <div v-if="error" class="mb-4 flex items-start gap-3 border border-[#F0C5C7] bg-[#FFF7F7] p-4 text-sm text-danger"><TriangleAlert :size="18" />{{ error }}</div>
      <div v-if="store.runs.filter((run) => run.summary.decision_report).length" class="table-scroll">
        <table class="data-table">
          <thead><tr><th>Run</th><th>Recommendation</th><th>Digest</th><th>Status</th><th>Format</th><th>Export</th><th /></tr></thead>
          <tbody>
            <tr v-for="run in store.runs.filter((item) => item.summary.decision_report)" :key="run.id">
              <td class="font-mono text-xs">{{ run.id }}</td>
              <td class="font-semibold text-success">{{ run.summary.decision_report?.recommended_candidate_id }}</td>
              <td class="font-mono text-xs">{{ run.summary.decision_report?.report_digest.slice(0, 14) }}…</td>
              <td class="capitalize">{{ run.status }}</td>
              <td><select v-model="selectedFormat[run.id]" class="select h-9 w-28"><option value="html">HTML</option><option value="markdown">Markdown</option><option value="json">JSON</option><option value="csv">CSV</option></select></td>
              <td><button type="button" class="secondary-button h-9" :disabled="exportMutation.isPending.value" @click="exportRun(run)"><Download :size="16" :stroke-width="1.75" /> Export</button></td>
              <td><RouterLink :to="`/runs/${run.id}`" class="text-primary"><ArrowRight :size="17" :stroke-width="1.75" /></RouterLink></td>
            </tr>
          </tbody>
        </table>
      </div>
      <EmptyState v-else title="No decision reports" description="A report becomes available after a run completes hard gates and Pareto analysis.">
        <RouterLink to="/runs" class="primary-button"><FileChartColumn :size="17" /> View runs</RouterLink>
      </EmptyState>
    </section>
  </div>
</template>
