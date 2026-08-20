<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import {
  Beaker,
  ChevronsLeft,
  ChevronsRight,
  Database,
  FileChartColumn,
  FlaskConical,
  Menu,
  PlaySquare,
  X,
} from '@lucide/vue'

import BrandMark from '@/components/BrandMark.vue'
import { useWorkspaceStore } from '@/stores/workspace'

const route = useRoute()
const store = useWorkspaceStore()

const nav = [
  { label: 'Overview', to: '/', icon: FileChartColumn, active: ['overview'] },
  { label: 'Datasets', to: '/datasets', icon: Database, active: ['datasets'] },
  {
    label: 'Experiments',
    to: '/experiments',
    icon: FlaskConical,
    active: ['experiments', 'experiment-new'],
  },
  { label: 'Runs', to: '/runs', icon: Beaker, active: ['runs', 'run-decision', 'blind-review'] },
  { label: 'Reports', to: '/reports', icon: FileChartColumn, active: ['reports'] },
]

const currentName = computed(() => String(route.name ?? ''))
</script>

<template>
  <div class="min-h-screen bg-white text-ink">
    <a href="#main-content" class="skip-link">Skip to content</a>
    <div
      v-if="store.sidebarOpen"
      class="fixed inset-0 z-40 bg-sidebar/55 md:hidden"
      aria-hidden="true"
      @click="store.closeSidebar"
    />

    <aside
      class="app-sidebar"
      :class="[
        store.sidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0',
        store.sidebarCollapsed ? 'md:w-[72px]' : 'md:w-[212px]',
      ]"
      aria-label="Primary navigation"
    >
      <div class="flex h-16 items-center gap-2.5 px-5">
        <BrandMark />
        <span v-if="!store.sidebarCollapsed" class="text-xl font-semibold tracking-[-0.02em] text-white">
          VLMForge
        </span>
        <button
          type="button"
          class="ml-auto rounded-md p-1.5 text-slate-300 hover:bg-white/10 hover:text-white md:hidden"
          aria-label="Close navigation"
          @click="store.closeSidebar"
        >
          <X :size="20" :stroke-width="1.75" />
        </button>
      </div>

      <nav class="mt-3 space-y-1 px-2.5">
        <RouterLink
          v-for="item in nav"
          :key="item.label"
          :to="item.to"
          class="sidebar-link"
          :class="item.active.includes(currentName) ? 'sidebar-link-active' : ''"
          :title="store.sidebarCollapsed ? item.label : undefined"
          @click="store.closeSidebar"
        >
          <component :is="item.icon" :size="20" :stroke-width="1.75" class="shrink-0" />
          <span v-if="!store.sidebarCollapsed">{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div class="mt-auto p-2.5">
        <button
          type="button"
          class="sidebar-link w-full"
          :aria-label="store.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'"
          @click="store.toggleSidebarCollapsed"
        >
          <ChevronsRight v-if="store.sidebarCollapsed" :size="20" :stroke-width="1.75" />
          <ChevronsLeft v-else :size="20" :stroke-width="1.75" />
          <span v-if="!store.sidebarCollapsed">Collapse</span>
        </button>
      </div>
    </aside>

    <div
      class="min-h-screen transition-[margin] duration-200"
      :class="store.sidebarCollapsed ? 'md:ml-[72px]' : 'md:ml-[212px]'"
    >
      <header class="mobile-header md:hidden">
        <button
          type="button"
          class="icon-button"
          aria-label="Open navigation"
          @click="store.toggleSidebar"
        >
          <Menu :size="20" :stroke-width="1.75" />
        </button>
        <div class="flex items-center gap-2">
          <BrandMark />
          <span class="font-semibold">VLMForge</span>
        </div>
        <RouterLink to="/runs" class="icon-button" aria-label="View runs">
          <PlaySquare :size="20" :stroke-width="1.75" />
        </RouterLink>
      </header>

      <div v-if="store.replayMode" class="replay-banner" role="status">
        <span class="h-2 w-2 rounded-full bg-primary" />
        Replay demo mode · deterministic local seed
        <button type="button" class="ml-auto text-xs font-semibold underline" @click="store.deactivateReplayMode">
          Dismiss label
        </button>
      </div>

      <main id="main-content" class="min-h-screen">
        <slot />
      </main>
    </div>

    <Transition name="toast">
      <div v-if="store.notice" class="toast" role="status">
        {{ store.notice }}
      </div>
    </Transition>
  </div>
</template>
