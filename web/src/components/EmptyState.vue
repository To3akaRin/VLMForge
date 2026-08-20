<script setup lang="ts">
import { Inbox } from '@lucide/vue'

defineProps<{ title: string; description: string }>()
</script>

<template>
  <div class="empty-state">
    <div class="mb-4 flex h-11 w-11 items-center justify-center rounded-lg bg-canvas text-muted">
      <Inbox :size="22" :stroke-width="1.75" />
    </div>
    <h2 class="text-base font-semibold">{{ title }}</h2>
    <p class="mt-1.5 max-w-sm text-sm leading-6 text-muted">{{ description }}</p>
    <div v-if="$slots.default" class="mt-5">
      <slot />
    </div>
  </div>
</template>
