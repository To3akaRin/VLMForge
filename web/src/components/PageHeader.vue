<script setup lang="ts">
import { ChevronRight } from '@lucide/vue'

defineProps<{
  title: string
  subtitle?: string
  breadcrumbs?: string[]
  compact?: boolean
}>()
</script>

<template>
  <header :class="compact ? 'page-header-compact' : 'page-header'">
    <div class="min-w-0">
      <div v-if="breadcrumbs?.length" class="breadcrumb" aria-label="Breadcrumb">
        <template v-for="(item, index) in breadcrumbs" :key="`${item}-${index}`">
          <ChevronRight v-if="index" :size="13" :stroke-width="1.75" />
          <span :class="index === breadcrumbs.length - 1 ? 'text-ink' : ''">{{ item }}</span>
        </template>
      </div>
      <h1 class="page-title">{{ title }}</h1>
      <p v-if="subtitle" class="page-subtitle">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.actions" class="flex shrink-0 items-center gap-3">
      <slot name="actions" />
    </div>
  </header>
</template>
