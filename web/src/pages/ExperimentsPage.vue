<script setup lang="ts">
import { Beaker, Plus, Play } from '@lucide/vue'

import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useWorkspaceStore } from '@/stores/workspace'
</script>

<template>
  <div class="page">
    <PageHeader title="Experiments" subtitle="Immutable comparison specs that freeze candidates, protocol, and decision gates.">
      <template #actions>
        <RouterLink to="/experiments/new" class="primary-button">
          <Plus :size="17" :stroke-width="1.75" /> New experiment
        </RouterLink>
      </template>
    </PageHeader>

    <section class="px-6 py-7 lg:px-8">
      <div v-if="useWorkspaceStore().experiments.length" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>Name</th><th>Dataset</th><th>Candidates</th><th>Human review</th><th>Created</th><th aria-label="Actions" /></tr>
          </thead>
          <tbody>
            <tr v-for="experiment in useWorkspaceStore().experiments" :key="experiment.id">
              <td class="font-semibold">{{ experiment.name }}</td>
              <td class="font-mono text-xs">{{ experiment.dataset_id }}</td>
              <td class="font-mono">{{ experiment.candidate_count }}</td>
              <td>{{ experiment.human_review ? 'Enabled' : 'Disabled' }}</td>
              <td>{{ new Date(experiment.created_at).toLocaleString() }}</td>
              <td class="text-right">
                <RouterLink to="/runs" class="inline-flex items-center gap-1 text-xs font-semibold text-primary">
                  Runs <Play :size="14" :stroke-width="1.75" />
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <EmptyState v-else title="No experiment specs" description="Build a four-step spec: dataset, candidates, protocol, then decision gates.">
        <RouterLink to="/experiments/new" class="primary-button">
          <Beaker :size="17" :stroke-width="1.75" /> Create experiment
        </RouterLink>
      </EmptyState>
    </section>
  </div>
</template>
