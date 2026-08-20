<script setup lang="ts">
import { computed, ref } from 'vue'

import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  CheckCircle2,
  FileArchive,
  FileCheck2,
  Import,
  RefreshCw,
  Trash2,
  TriangleAlert,
  UploadCloud,
} from '@lucide/vue'

import { ApiError, api } from '@/api/client'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useWorkspaceStore } from '@/stores/workspace'
import type { DatasetValidationResult } from '@/types/api'

const store = useWorkspaceStore()
const queryClient = useQueryClient()
const fileInput = ref<HTMLInputElement | null>(null)
const selectedFile = ref<File | null>(null)
const validation = ref<DatasetValidationResult | null>(null)
const dragActive = ref(false)

const datasetsQuery = useQuery({ queryKey: ['datasets'], queryFn: api.listDatasets })
const visibleDatasets = computed(() => {
  const rows = datasetsQuery.data.value?.list ?? []
  const known = store.datasets.filter((dataset) => !rows.some((row) => row.id === dataset.id))
  return [...known, ...rows]
})

const validateMutation = useMutation({
  mutationFn: (file: File) => api.validateDataset(file),
  onSuccess: (result) => {
    validation.value = result
  },
})

const importMutation = useMutation({
  mutationFn: (file: File) => api.importDataset(file),
  onSuccess: async (dataset) => {
    store.rememberDataset(dataset)
    store.showNotice(`${dataset.name}@${dataset.version} imported.`)
    selectedFile.value = null
    validation.value = null
    await queryClient.invalidateQueries({ queryKey: ['datasets'] })
  },
})

const deleteMutation = useMutation({
  mutationFn: (datasetId: string) => api.deleteDataset(datasetId),
  onSuccess: async () => queryClient.invalidateQueries({ queryKey: ['datasets'] }),
})

function chooseFile(file?: File): void {
  if (!file) return
  selectedFile.value = file
  validation.value = null
}

function handleDrop(event: DragEvent): void {
  dragActive.value = false
  chooseFile(event.dataTransfer?.files[0])
}

function validate(): void {
  if (selectedFile.value) validateMutation.mutate(selectedFile.value)
}

function importSelected(): void {
  if (selectedFile.value && validation.value?.valid) importMutation.mutate(selectedFile.value)
}

function activateReplay(): void {
  store.activateReplayMode('API unavailable — loaded the explicit Replay dataset seed.')
}
</script>

<template>
  <div class="page">
    <PageHeader
      title="Datasets"
      subtitle="Validate a versioned ZIP snapshot before it becomes part of a reproducible experiment."
    >
      <template #actions>
        <button type="button" class="secondary-button" @click="fileInput?.click()">
          <UploadCloud :size="17" :stroke-width="1.75" /> Select ZIP
        </button>
      </template>
    </PageHeader>

    <section class="grid gap-8 px-6 py-7 xl:grid-cols-[minmax(0,1fr)_390px] lg:px-8">
      <div>
        <h2 class="section-label">Dataset snapshots</h2>
        <p class="mt-1 text-xs text-muted">Imported snapshots are immutable and addressed by content digest.</p>

        <div v-if="datasetsQuery.isError.value" class="mt-4 flex items-start gap-3 border border-[#F0C5C7] bg-[#FFF7F7] p-4 text-sm" role="alert">
          <TriangleAlert :size="18" :stroke-width="1.75" class="mt-0.5 shrink-0 text-danger" />
          <div class="min-w-0">
            <div class="font-semibold text-danger">Dataset API is unavailable</div>
            <p class="mt-1 text-muted">Connect the FastAPI service, or explicitly load the deterministic Replay seed.</p>
            <button type="button" class="mt-3 text-xs font-semibold text-primary underline" @click="activateReplay">
              Load Replay seed
            </button>
          </div>
        </div>

        <div v-if="visibleDatasets.length" class="table-scroll mt-4">
          <table class="data-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Version</th>
                <th>Cases</th>
                <th>Digest</th>
                <th>Imported</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              <tr v-for="dataset in visibleDatasets" :key="dataset.id">
                <td>
                  <div class="font-semibold">{{ dataset.name }}</div>
                  <div class="mt-1 max-w-[280px] truncate text-xs text-muted">{{ dataset.description || 'No description' }}</div>
                </td>
                <td class="font-mono">{{ dataset.version }}</td>
                <td class="font-mono">{{ dataset.case_count }}</td>
                <td class="font-mono text-xs">{{ dataset.digest.slice(0, 12) }}…</td>
                <td>{{ new Date(dataset.created_at).toLocaleDateString() }}</td>
                <td class="text-right">
                  <button
                    v-if="!store.replayMode || dataset.id !== 'retail-replay-demo'"
                    type="button"
                    class="icon-button text-danger"
                    aria-label="Delete dataset"
                    :disabled="deleteMutation.isPending.value"
                    @click="deleteMutation.mutate(dataset.id)"
                  >
                    <Trash2 :size="17" :stroke-width="1.75" />
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <EmptyState
          v-else-if="!datasetsQuery.isLoading.value && !datasetsQuery.isError.value"
          title="No dataset snapshots"
          description="Select a ZIP containing dataset.yaml, cases.jsonl, a JSON Schema, prompt, rules, and image files."
        />
      </div>

      <aside>
        <h2 class="section-label">Import preflight</h2>
        <input
          ref="fileInput"
          class="sr-only"
          type="file"
          accept=".zip,application/zip"
          data-testid="dataset-file"
          @change="chooseFile(($event.target as HTMLInputElement).files?.[0])"
        />
        <button
          type="button"
          class="mt-4 flex min-h-44 w-full flex-col items-center justify-center border border-dashed px-6 text-center transition-colors"
          :class="dragActive ? 'border-primary bg-[#F3F7FF]' : 'border-[#B9C1CD] bg-canvas hover:border-primary'"
          @click="fileInput?.click()"
          @dragover.prevent="dragActive = true"
          @dragleave.prevent="dragActive = false"
          @drop.prevent="handleDrop"
        >
          <FileArchive :size="28" :stroke-width="1.5" class="text-primary" />
          <span class="mt-3 text-sm font-semibold">{{ selectedFile?.name ?? 'Drop a dataset ZIP here' }}</span>
          <span class="mt-1 text-xs text-muted">Maximum size is controlled by the API.</span>
        </button>

        <div v-if="selectedFile" class="mt-4 border-y border-line py-4">
          <div class="flex items-center justify-between text-xs">
            <span class="text-muted">Selected file</span>
            <span class="font-mono">{{ (selectedFile.size / 1024 / 1024).toFixed(2) }} MB</span>
          </div>
          <button
            type="button"
            class="secondary-button mt-4 w-full"
            :disabled="validateMutation.isPending.value"
            data-testid="validate-dataset"
            @click="validate"
          >
            <RefreshCw v-if="validateMutation.isPending.value" :size="17" class="animate-spin" />
            <FileCheck2 v-else :size="17" :stroke-width="1.75" />
            {{ validateMutation.isPending.value ? 'Validating…' : 'Validate snapshot' }}
          </button>
        </div>

        <div v-if="validation" class="mt-4 border border-[#BFE1CD] bg-[#F4FBF7] p-4" data-testid="validation-result">
          <div class="flex items-center gap-2 text-sm font-semibold text-success">
            <CheckCircle2 :size="18" :stroke-width="1.75" /> Validation passed
          </div>
          <dl class="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 text-xs">
            <div><dt class="text-muted">Dataset</dt><dd class="mt-1 font-semibold">{{ validation.manifest.name }}</dd></div>
            <div><dt class="text-muted">Version</dt><dd class="mt-1 font-mono">{{ validation.manifest.version }}</dd></div>
            <div><dt class="text-muted">Cases</dt><dd class="mt-1 font-mono">{{ validation.case_count }}</dd></div>
            <div><dt class="text-muted">Images</dt><dd class="mt-1 font-mono">{{ validation.image_count }}</dd></div>
          </dl>
          <div v-if="validation.warnings.length" class="mt-4 text-xs text-warning">
            {{ validation.warnings.join(' · ') }}
          </div>
          <button
            type="button"
            class="primary-button mt-4 w-full"
            :disabled="importMutation.isPending.value"
            data-testid="import-dataset"
            @click="importSelected"
          >
            <Import :size="17" :stroke-width="1.75" />
            {{ importMutation.isPending.value ? 'Importing…' : 'Import frozen snapshot' }}
          </button>
        </div>

        <p v-if="validateMutation.error.value" class="mt-3 text-xs leading-5 text-danger" role="alert">
          {{ validateMutation.error.value instanceof ApiError ? validateMutation.error.value.message : 'Validation failed.' }}
        </p>
      </aside>
    </section>
  </div>
</template>
