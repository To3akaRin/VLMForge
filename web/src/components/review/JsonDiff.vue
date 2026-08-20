<script setup lang="ts">
import { computed } from 'vue'

import { Clipboard } from '@lucide/vue'

const props = defineProps<{
  label: string
  value: Record<string, unknown>
  compare: Record<string, unknown>
  tone: 'remove' | 'add'
}>()

const lines = computed(() => JSON.stringify(props.value, null, 2).split('\n'))
const compareLines = computed(() => new Set(JSON.stringify(props.compare, null, 2).split('\n')))

async function copy(): Promise<void> {
  await navigator.clipboard.writeText(JSON.stringify(props.value, null, 2))
}
</script>

<template>
  <section class="overflow-hidden border border-line bg-white" :aria-label="`${label} JSON output`">
    <div class="flex h-11 items-center border-b border-line px-4">
      <h2 class="text-sm font-semibold">{{ label }}</h2>
      <button type="button" class="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-primary" @click="copy"><Clipboard :size="14" :stroke-width="1.75" /> Copy</button>
    </div>
    <div class="max-h-[340px] overflow-auto py-3 font-mono text-[11px] leading-[19px] sm:text-xs">
      <div
        v-for="(line, index) in lines"
        :key="`${index}-${line}`"
        class="grid grid-cols-[38px_minmax(0,1fr)]"
        :class="!compareLines.has(line) ? (tone === 'remove' ? 'bg-[#FFF0F0]' : 'bg-[#ECF8F1]') : ''"
      >
        <span class="select-none border-r border-line pr-2 text-right text-[#8B95A4]">{{ index + 1 }}</span>
        <code class="whitespace-pre px-3 text-[#1D2838]">{{ line }}</code>
      </div>
    </div>
  </section>
</template>
