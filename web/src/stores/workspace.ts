import { computed, ref } from 'vue'

import { defineStore } from 'pinia'

import { replayDataset, replayExperiment, replayReview, replayRun } from '@/api/replaySeed'
import type { DatasetSummary, ExperimentDetail, ReviewTask, RunDetail } from '@/types/api'

export const useWorkspaceStore = defineStore('workspace', () => {
  const sidebarOpen = ref(false)
  const sidebarCollapsed = ref(false)
  const replayMode = ref(false)
  const notice = ref<string | null>(null)
  const datasets = ref<DatasetSummary[]>([])
  const experiments = ref<ExperimentDetail[]>([])
  const runs = ref<RunDetail[]>([])
  const reviews = ref<ReviewTask[]>([])

  const latestRun = computed(() => runs.value[0] ?? null)

  function toggleSidebar(): void {
    sidebarOpen.value = !sidebarOpen.value
  }

  function closeSidebar(): void {
    sidebarOpen.value = false
  }

  function toggleSidebarCollapsed(): void {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }

  function showNotice(message: string): void {
    notice.value = message
    window.setTimeout(() => {
      if (notice.value === message) notice.value = null
    }, 3600)
  }

  function rememberDataset(dataset: DatasetSummary): void {
    datasets.value = [dataset, ...datasets.value.filter((item) => item.id !== dataset.id)]
  }

  function rememberExperiment(experiment: ExperimentDetail): void {
    experiments.value = [
      experiment,
      ...experiments.value.filter((item) => item.id !== experiment.id),
    ]
  }

  function rememberRun(run: RunDetail): void {
    runs.value = [run, ...runs.value.filter((item) => item.id !== run.id)]
  }

  function rememberReview(review: ReviewTask): void {
    reviews.value = [review, ...reviews.value.filter((item) => item.id !== review.id)]
  }

  function activateReplayMode(reason = 'API unavailable — using the deterministic Replay demo.'): RunDetail {
    replayMode.value = true
    rememberDataset(replayDataset)
    rememberExperiment(replayExperiment)
    rememberRun(structuredClone(replayRun))
    rememberReview(structuredClone(replayReview))
    showNotice(reason)
    return structuredClone(replayRun)
  }

  function deactivateReplayMode(): void {
    replayMode.value = false
  }

  return {
    sidebarOpen,
    sidebarCollapsed,
    replayMode,
    notice,
    datasets,
    experiments,
    runs,
    reviews,
    latestRun,
    toggleSidebar,
    closeSidebar,
    toggleSidebarCollapsed,
    showNotice,
    rememberDataset,
    rememberExperiment,
    rememberRun,
    rememberReview,
    activateReplayMode,
    deactivateReplayMode,
  }
})
