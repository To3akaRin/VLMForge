<script setup lang="ts">
import { computed } from 'vue'

import { ChevronLeft, ChevronRight, Clipboard, ExternalLink, Image, X } from '@lucide/vue'

import type { FailureCase } from '@/types/api'

const props = defineProps<{
  failure: FailureCase | null
  index: number
  total: number
  closable?: boolean
}>()
defineEmits<{ close: []; previous: []; next: [] }>()

const json = computed(() => (props.failure ? JSON.stringify(props.failure.output, null, 2) : ''))

async function copyOutput(): Promise<void> {
  if (json.value) await navigator.clipboard.writeText(json.value)
}
</script>

<template>
  <aside class="h-full min-h-0 bg-white" aria-label="Failure inspector">
    <div class="flex h-14 items-center border-b border-line px-4">
      <h2 class="text-sm font-semibold">Selected failed case</h2>
      <div class="ml-auto flex items-center gap-1">
        <button type="button" class="icon-button h-8 w-8" aria-label="Previous failure" :disabled="index <= 0" @click="$emit('previous')"><ChevronLeft :size="17" :stroke-width="1.75" /></button>
        <span class="min-w-14 text-center font-mono text-[11px]">{{ total ? index + 1 : 0 }} / {{ total }}</span>
        <button type="button" class="icon-button h-8 w-8" aria-label="Next failure" :disabled="index >= total - 1" @click="$emit('next')"><ChevronRight :size="17" :stroke-width="1.75" /></button>
        <button v-if="closable" type="button" class="icon-button h-8 w-8" aria-label="Close inspector" @click="$emit('close')"><X :size="17" :stroke-width="1.75" /></button>
      </div>
    </div>

    <div v-if="failure" class="h-[calc(100%-56px)] overflow-y-auto">
      <dl class="grid grid-cols-[108px_1fr] gap-x-3 gap-y-2 border-b border-line p-4 text-xs">
        <dt class="text-muted">Case ID</dt><dd class="font-mono font-semibold">{{ failure.case_id }}</dd>
        <dt class="text-muted">Candidate</dt><dd><span class="mr-2 inline-block h-2 w-2 rounded-full bg-success" />{{ failure.candidate_name }}</dd>
        <dt class="text-muted">Failure type</dt><dd><span class="bg-[#FFF0F0] px-2 py-1 text-danger">{{ failure.failure_type }}</span></dd>
        <dt class="text-muted">Attempt</dt><dd class="font-mono">{{ failure.attempt }}</dd>
        <dt class="text-muted">Timestamp</dt><dd>{{ new Date(failure.timestamp).toLocaleString() }}</dd>
      </dl>

      <section class="border-b border-line">
        <h3 class="flex items-center gap-2 px-4 py-3 text-xs font-semibold"><Image :size="16" :stroke-width="1.75" /> Input image</h3>
        <img :src="failure.image_url" alt="Retail hoodie input for failed case" class="mx-auto mb-4 h-44 w-[calc(100%-2rem)] object-cover" />
      </section>

      <section class="border-b border-line">
        <div class="flex items-center justify-between px-4 py-3">
          <h3 class="text-xs font-semibold">Model output (JSON)</h3>
          <button type="button" class="inline-flex items-center gap-1 text-xs font-semibold text-primary" @click="copyOutput"><Clipboard :size="14" :stroke-width="1.75" /> Copy</button>
        </div>
        <pre class="max-h-[300px] overflow-auto border-t border-line bg-[#FCFDFE] p-4 font-mono text-[11px] leading-5"><code>{{ json }}</code></pre>
      </section>

      <section class="p-4">
        <div class="flex items-center gap-2">
          <h3 class="text-xs font-semibold">Rule failure</h3>
          <span class="bg-[#FFF0F0] px-2 py-1 font-mono text-[10px] text-danger">{{ failure.rule_id }}</span>
        </div>
        <p class="mt-3 text-xs leading-5 text-muted">{{ failure.rule }}</p>
        <div class="mt-3 grid grid-cols-[72px_1fr] gap-2 text-xs">
          <span class="text-muted">Expected</span>
          <div class="flex flex-wrap gap-1"><span v-for="value in failure.expected" :key="value" class="bg-canvas px-2 py-1">{{ value }}</span></div>
          <span class="text-muted">Actual</span><span class="w-fit bg-[#FFF0F0] px-2 py-1 font-mono text-danger">{{ failure.actual }}</span>
        </div>
        <RouterLink to="/datasets" class="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-primary">
          View rule in schema <ExternalLink :size="13" :stroke-width="1.75" />
        </RouterLink>
      </section>
    </div>

    <div v-else class="empty-state min-h-72">
      <h3 class="text-sm font-semibold">No detailed failure selected</h3>
      <p class="mt-2 text-xs leading-5 text-muted">Detailed case payloads appear here when the run summary exposes them.</p>
    </div>
  </aside>
</template>
