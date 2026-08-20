<script setup lang="ts">
import { useRouter } from 'vue-router'

import { useMutation } from '@tanstack/vue-query'
import { ArrowRight, Beaker, Play } from '@lucide/vue'

import { ApiError, api } from '@/api/client'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusLabel from '@/components/StatusLabel.vue'
import { useWorkspaceStore } from '@/stores/workspace'

const router = useRouter()
const store = useWorkspaceStore()

const demoMutation = useMutation({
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
</script>

<template>
  <div class="page">
    <PageHeader title="Runs" subtitle="Current-session executions and resumable LangGraph state.">
      <template #actions>
        <button type="button" class="primary-button" :disabled="demoMutation.isPending.value" @click="demoMutation.mutate()">
          <Play :size="17" :stroke-width="1.75" /> Start Replay demo
        </button>
      </template>
    </PageHeader>
    <section class="px-6 py-7 lg:px-8">
      <div v-if="store.runs.length" class="table-scroll">
        <table class="data-table">
          <thead><tr><th>Run ID</th><th>Experiment</th><th>Status</th><th>Progress</th><th>Started</th><th>Finished</th><th /></tr></thead>
          <tbody>
            <tr v-for="run in store.runs" :key="run.id" class="cursor-pointer" @click="router.push(`/runs/${run.id}`)">
              <td class="font-mono text-xs">{{ run.id }}</td>
              <td class="font-mono text-xs">{{ run.experiment_id }}</td>
              <td><StatusLabel :status="run.status" /></td>
              <td class="font-mono">{{ run.progress_completed }} / {{ run.progress_total }}</td>
              <td>{{ run.started_at ? new Date(run.started_at).toLocaleString() : 'Pending' }}</td>
              <td>{{ run.finished_at ? new Date(run.finished_at).toLocaleString() : '—' }}</td>
              <td class="text-primary"><ArrowRight :size="17" :stroke-width="1.75" /></td>
            </tr>
          </tbody>
        </table>
      </div>
      <EmptyState v-else title="No runs in this session" description="Start the no-key Replay demo or launch an immutable experiment spec.">
        <div class="flex flex-wrap justify-center gap-3">
          <button type="button" class="primary-button" @click="demoMutation.mutate()"><Play :size="17" /> Replay demo</button>
          <RouterLink to="/experiments/new" class="secondary-button"><Beaker :size="17" /> New experiment</RouterLink>
        </div>
      </EmptyState>
    </section>
  </div>
</template>
