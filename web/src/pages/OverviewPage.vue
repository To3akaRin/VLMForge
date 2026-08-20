<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  ArrowRight,
  Beaker,
  CheckCircle2,
  Database,
  Gauge,
  Play,
  TriangleAlert,
} from '@lucide/vue'

import { ApiError, api } from '@/api/client'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusLabel from '@/components/StatusLabel.vue'
import { useWorkspaceStore } from '@/stores/workspace'

const router = useRouter()
const store = useWorkspaceStore()

const datasetsQuery = useQuery({
  queryKey: ['datasets'],
  queryFn: api.listDatasets,
})

const startDemo = useMutation({
  mutationFn: api.startDemo,
  onSuccess: async (run) => {
    store.rememberRun(run)
    await router.push(`/runs/${run.id}`)
  },
  onError: async (error) => {
    if (error instanceof ApiError && error.statusCode === null) {
      const run = store.activateReplayMode()
      await router.push(`/runs/${run.id}`)
    }
  },
})

const datasetTotal = computed(() => datasetsQuery.data.value?.total ?? store.datasets.length)
const completedRuns = computed(() => store.runs.filter((run) => run.status === 'completed').length)
const latestRun = computed(() => store.latestRun)

async function openLatest(): Promise<void> {
  if (latestRun.value) await router.push(`/runs/${latestRun.value.id}`)
}
</script>

<template>
  <div class="page">
    <PageHeader
      title="Overview"
      subtitle="Evaluate visual models against your own images, schemas, and deployment constraints."
    >
      <template #actions>
        <button
          type="button"
          class="primary-button"
          :disabled="startDemo.isPending.value"
          data-testid="start-demo"
          @click="startDemo.mutate()"
        >
          <Play :size="17" :stroke-width="1.75" />
          {{ startDemo.isPending.value ? 'Starting…' : 'Start Replay demo' }}
        </button>
      </template>
    </PageHeader>

    <section class="px-6 py-7 lg:px-8">
      <div
        v-if="startDemo.error.value && !(startDemo.error.value instanceof ApiError && startDemo.error.value.statusCode === null)"
        class="mb-5 flex items-start gap-3 border border-[#F0C5C7] bg-[#FFF7F7] p-4 text-sm text-danger"
        role="alert"
      >
        <TriangleAlert :size="18" :stroke-width="1.75" class="mt-0.5 shrink-0" />
        {{ startDemo.error.value.message }}
      </div>

      <div class="grid border-y border-line md:grid-cols-3 md:divide-x md:divide-line">
        <div class="flex items-center gap-4 py-5 md:px-5 md:first:pl-0">
          <Database :size="22" :stroke-width="1.75" class="text-primary" />
          <div>
            <div class="metric-number">{{ datasetTotal }}</div>
            <div class="metric-label">Dataset snapshots</div>
          </div>
        </div>
        <div class="flex items-center gap-4 border-t border-line py-5 md:border-t-0 md:px-5">
          <Beaker :size="22" :stroke-width="1.75" class="text-primary" />
          <div>
            <div class="metric-number">{{ store.runs.length }}</div>
            <div class="metric-label">Runs this session</div>
          </div>
        </div>
        <div class="flex items-center gap-4 border-t border-line py-5 md:border-t-0 md:px-5">
          <CheckCircle2 :size="22" :stroke-width="1.75" class="text-success" />
          <div>
            <div class="metric-number">{{ completedRuns }}</div>
            <div class="metric-label">Decision reports ready</div>
          </div>
        </div>
      </div>

      <div class="mt-8 grid gap-8 xl:grid-cols-[minmax(0,1fr)_360px]">
        <section>
          <div class="mb-3 flex items-center justify-between">
            <h2 class="section-label">Recent run</h2>
            <RouterLink to="/runs" class="ghost-button h-8 px-2 text-xs">
              View all <ArrowRight :size="15" :stroke-width="1.75" />
            </RouterLink>
          </div>
          <div v-if="latestRun" class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Status</th>
                  <th>Progress</th>
                  <th>Started</th>
                  <th aria-label="Open" />
                </tr>
              </thead>
              <tbody>
                <tr class="cursor-pointer" @click="openLatest">
                  <td class="font-semibold">Retail Product Extraction</td>
                  <td><StatusLabel :status="latestRun.status" /></td>
                  <td class="font-mono">{{ latestRun.progress_completed }} / {{ latestRun.progress_total }}</td>
                  <td>{{ latestRun.started_at ? new Date(latestRun.started_at).toLocaleString() : 'Pending' }}</td>
                  <td class="text-right text-primary"><ArrowRight :size="17" :stroke-width="1.75" /></td>
                </tr>
              </tbody>
            </table>
          </div>
          <EmptyState
            v-else
            title="No runs yet"
            description="Start the deterministic Replay demo or create an experiment to generate your first decision."
          >
            <button type="button" class="secondary-button" @click="startDemo.mutate()">
              <Play :size="17" :stroke-width="1.75" /> Start Replay demo
            </button>
          </EmptyState>
        </section>

        <aside class="border-l-0 border-line xl:border-l xl:pl-8">
          <h2 class="section-label">Evaluation protocol</h2>
          <ol class="mt-4 space-y-5">
            <li class="flex gap-3">
              <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line text-xs font-semibold">1</span>
              <div>
                <div class="text-sm font-semibold">Freeze a private dataset</div>
                <p class="mt-1 text-xs leading-5 text-muted">Images, prompt, JSON Schema, rules, and expected outputs.</p>
              </div>
            </li>
            <li class="flex gap-3">
              <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line text-xs font-semibold">2</span>
              <div>
                <div class="text-sm font-semibold">Run comparable candidates</div>
                <p class="mt-1 text-xs leading-5 text-muted">Pinned routes, seeded ordering, repeatable runs, and measured cost.</p>
              </div>
            </li>
            <li class="flex gap-3">
              <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line text-xs font-semibold">3</span>
              <div>
                <div class="text-sm font-semibold">Apply gates before ranking</div>
                <p class="mt-1 text-xs leading-5 text-muted">Only eligible candidates enter the Pareto decision surface.</p>
              </div>
            </li>
          </ol>
          <RouterLink to="/experiments/new" class="mt-6 inline-flex items-center gap-2 text-sm font-semibold text-primary">
            Configure an experiment <Gauge :size="16" :stroke-width="1.75" />
          </RouterLink>
        </aside>
      </div>
    </section>
  </div>
</template>
