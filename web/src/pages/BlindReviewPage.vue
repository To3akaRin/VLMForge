<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  PauseCircle,
  Play,
  RefreshCw,
  Square,
  TriangleAlert,
} from '@lucide/vue'

import { ApiError, api } from '@/api/client'
import { replayReview, replayRun } from '@/api/replaySeed'
import JsonDiff from '@/components/review/JsonDiff.vue'
import { useWorkspaceStore } from '@/stores/workspace'
import type { ReviewCase, ReviewDecision, ReviewTask } from '@/types/api'

const props = defineProps<{ reviewId: string }>()
const route = useRoute()
const router = useRouter()
const store = useWorkspaceStore()
const caseIndex = ref(0)
const selections = reactive<Record<string, string>>({})
const notes = reactive<Record<string, string>>({})

const reviewQuery = useQuery({
  queryKey: ['review', props.reviewId],
  queryFn: async () => {
    try {
      return await api.getReview(props.reviewId)
    } catch (error) {
      if (error instanceof ApiError && error.statusCode === null && props.reviewId === replayReview.id) {
        store.activateReplayMode()
        return structuredClone(replayReview)
      }
      throw error
    }
  },
})

const review = computed<ReviewTask | null>(() => reviewQuery.data.value ?? null)
const cases = computed<ReviewCase[]>(() => {
  const value = review.value?.prompt.cases
  return Array.isArray(value) ? (value as ReviewCase[]) : []
})
const currentCase = computed(() => cases.value[caseIndex.value] ?? null)
const optionA = computed(() => currentCase.value?.options[0] ?? null)
const optionB = computed(() => currentCase.value?.options[1] ?? null)
const completedCount = computed(() => cases.value.filter((item) => Boolean(selections[item.case_id])).length)
const remaining = computed(() => Math.max(0, cases.value.length - completedCount.value))
const allComplete = computed(() => cases.value.length > 0 && completedCount.value === cases.value.length)
const runId = computed(() => {
  const queryRun = route.query.run
  return typeof queryRun === 'string' && queryRun ? queryRun : null
})

const submitMutation = useMutation({
  mutationFn: async () => {
    const decisions: ReviewDecision[] = cases.value.map((item) => ({
      case_id: item.case_id,
      winner_option_id: selections[item.case_id]!,
      note: notes[item.case_id]?.trim() || null,
    }))
    try {
      return await api.submitReview(props.reviewId, decisions)
    } catch (error) {
      if (error instanceof ApiError && error.statusCode === null && props.reviewId === replayReview.id) {
        return { run_id: replayRun.id, accepted: decisions.length, resumed: true }
      }
      throw error
    }
  },
  onSuccess: async (result) => {
    store.showNotice('All blind decisions were saved; LangGraph resumed.')
    await router.push(`/runs/${result.run_id}`)
  },
})

function select(optionId: string): void {
  if (!currentCase.value) return
  selections[currentCase.value.case_id] = optionId
}

function next(): void {
  if (caseIndex.value < cases.value.length - 1) caseIndex.value += 1
}

function previous(): void {
  if (caseIndex.value > 0) caseIndex.value -= 1
}

function exitReview(): void {
  void router.push(runId.value ? `/runs/${runId.value}` : '/runs')
}

function keyHandler(event: KeyboardEvent): void {
  if (event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLInputElement) return
  const key = event.key.toLowerCase()
  if (key === 'a' && optionA.value) select(optionA.value.option_id)
  if (key === 'b' && optionB.value) select(optionB.value.option_id)
  if (key === 'n') next()
  if (key === 'p') previous()
  if (key === 'escape') exitReview()
}

onMounted(() => window.addEventListener('keydown', keyHandler))
onBeforeUnmount(() => window.removeEventListener('keydown', keyHandler))
</script>

<template>
  <div class="page max-w-none">
    <header class="border-b border-line px-6 pb-4 pt-5 lg:px-8">
      <div class="breadcrumb">
        <span>Runs</span><span>/</span><span>{{ runId ?? 'review' }}</span><span>/</span><span class="text-ink">Blind review</span>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 class="page-title">Anonymous review</h1>
          <div class="mt-2 flex items-center gap-2 text-sm">
            <PauseCircle :size="18" :stroke-width="1.75" class="text-warning" />
            <span class="font-semibold text-warning">Run paused</span>
            <span class="text-muted">· {{ remaining }} comparisons remaining</span>
          </div>
        </div>
        <div class="flex items-center gap-3">
          <button type="button" class="secondary-button" @click="exitReview">
            <Square :size="15" :stroke-width="1.75" /> Exit review
          </button>
          <button
            type="button"
            class="primary-button"
            :disabled="!allComplete || submitMutation.isPending.value"
            data-testid="submit-review"
            @click="submitMutation.mutate()"
          >
            <Play :size="17" :stroke-width="1.75" />
            {{ submitMutation.isPending.value ? 'Submitting…' : 'Submit all & resume run' }}
          </button>
        </div>
      </div>
    </header>

    <div v-if="reviewQuery.isLoading.value" class="flex min-h-[500px] items-center justify-center text-sm text-muted">
      <RefreshCw :size="18" class="mr-2 animate-spin" /> Loading review…
    </div>
    <div v-else-if="reviewQuery.isError.value" class="m-6 flex gap-3 border border-[#F0C5C7] bg-[#FFF7F7] p-4 text-sm text-danger">
      <TriangleAlert :size="18" /> {{ reviewQuery.error.value?.message }}
    </div>

    <div v-else-if="review" class="grid min-h-[calc(100vh-139px)] xl:grid-cols-[minmax(0,1fr)_315px]">
      <main class="min-w-0 px-5 py-5 lg:px-7">
        <div v-if="!currentCase || !optionA || !optionB" class="flex gap-3 border border-[#F0D9A6] bg-[#FFFBF1] p-4 text-sm text-warning" role="alert">
          <TriangleAlert :size="18" class="shrink-0" />
          <span>This task has no complete two-option comparisons. VLMForge will not invent outputs or model identities.</span>
        </div>

        <section v-else>
          <div class="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="text-xs font-semibold">Current case</h2>
              <p class="mt-1 font-mono text-sm font-semibold">{{ currentCase.case_id }}</p>
            </div>
            <div class="flex items-center gap-2">
              <button type="button" class="icon-button" :disabled="caseIndex === 0" aria-label="Previous comparison" @click="previous"><ChevronLeft :size="18" :stroke-width="1.75" /></button>
              <span class="min-w-16 text-center font-mono text-xs">{{ caseIndex + 1 }} / {{ cases.length }}</span>
              <button type="button" class="icon-button" :disabled="caseIndex >= cases.length - 1" aria-label="Next comparison" @click="next"><ChevronRight :size="18" :stroke-width="1.75" /></button>
            </div>
          </div>

          <div v-if="currentCase.image_url" class="mt-4">
            <h2 class="mb-2 text-xs font-semibold">Input image</h2>
            <img :src="currentCase.image_url" alt="Retail product input for anonymous comparison" class="h-[190px] w-[320px] max-w-full object-cover" />
          </div>
          <p v-else class="mt-4 border-y border-line py-3 text-xs text-muted">
            The API keeps this comparison tied to its dataset case; no public image URL is exposed.
          </p>

          <div class="mt-4 grid gap-4 lg:grid-cols-2">
            <JsonDiff label="Output A" :value="optionA.output" :compare="optionB.output" tone="remove" />
            <JsonDiff label="Output B" :value="optionB.output" :compare="optionA.output" tone="add" />
          </div>

          <section class="mt-4 border border-line">
            <div class="border-b border-line px-4 py-3">
              <h2 class="text-sm font-semibold">Review rubric</h2>
              <p class="mt-1 text-xs text-muted">Compare visual accuracy, schema usefulness, and business-rule fitness. The server records only the winning anonymous option.</p>
            </div>
            <div class="grid gap-0 sm:grid-cols-2">
              <button
                type="button"
                class="flex min-h-16 items-center justify-center gap-3 border-b border-line px-4 text-sm font-semibold sm:border-b-0 sm:border-r"
                :class="selections[currentCase.case_id] === optionA.option_id ? 'bg-[#F3F7FF] text-primary' : 'hover:bg-canvas'"
                data-testid="prefer-a"
                @click="select(optionA.option_id)"
              >
                <span class="flex h-5 w-5 items-center justify-center rounded-full border" :class="selections[currentCase.case_id] === optionA.option_id ? 'border-primary bg-primary text-white' : 'border-[#9AA3B0]'">
                  <Check v-if="selections[currentCase.case_id] === optionA.option_id" :size="12" />
                </span>
                Prefer output A
              </button>
              <button
                type="button"
                class="flex min-h-16 items-center justify-center gap-3 px-4 text-sm font-semibold"
                :class="selections[currentCase.case_id] === optionB.option_id ? 'bg-[#F3F7FF] text-primary' : 'hover:bg-canvas'"
                data-testid="prefer-b"
                @click="select(optionB.option_id)"
              >
                <span class="flex h-5 w-5 items-center justify-center rounded-full border" :class="selections[currentCase.case_id] === optionB.option_id ? 'border-primary bg-primary text-white' : 'border-[#9AA3B0]'">
                  <Check v-if="selections[currentCase.case_id] === optionB.option_id" :size="12" />
                </span>
                Prefer output B
              </button>
            </div>
          </section>

          <label class="mt-4 block border border-line p-4">
            <span class="field-label">Case note (optional)</span>
            <textarea v-model="notes[currentCase.case_id]" class="textarea" maxlength="1000" placeholder="Record the decisive difference or edge case…" />
            <span class="field-help">Maximum 1,000 characters. Saved with this case decision.</span>
          </label>

          <div class="mt-4 flex justify-end">
            <button type="button" class="primary-button" :disabled="!selections[currentCase.case_id] || caseIndex >= cases.length - 1" @click="next">
              Save & next <ChevronRight :size="17" :stroke-width="1.75" />
            </button>
          </div>
        </section>
      </main>

      <aside class="border-t border-line bg-white px-5 py-5 xl:border-l xl:border-t-0">
        <h2 class="text-sm font-semibold">Review progress</h2>
        <div class="mt-4 flex items-center justify-between text-xs">
          <span class="font-mono font-semibold">{{ completedCount }} / {{ cases.length }} decided</span>
          <span class="font-mono text-muted">{{ cases.length ? Math.round((completedCount / cases.length) * 100) : 0 }}%</span>
        </div>
        <div class="mt-2 h-2 overflow-hidden rounded-full bg-[#E8EBF0]">
          <div class="h-full bg-primary" :style="{ width: `${cases.length ? (completedCount / cases.length) * 100 : 0}%` }" />
        </div>

        <div class="mt-6 border-t border-line pt-5">
          <h3 class="text-xs font-semibold">Keyboard shortcuts</h3>
          <dl class="mt-4 grid grid-cols-[46px_1fr] gap-y-3 text-xs">
            <dt><kbd class="rounded border border-line bg-canvas px-2 py-1 font-mono">A</kbd></dt><dd>Prefer A</dd>
            <dt><kbd class="rounded border border-line bg-canvas px-2 py-1 font-mono">B</kbd></dt><dd>Prefer B</dd>
            <dt><kbd class="rounded border border-line bg-canvas px-2 py-1 font-mono">N</kbd></dt><dd>Next comparison</dd>
            <dt><kbd class="rounded border border-line bg-canvas px-2 py-1 font-mono">P</kbd></dt><dd>Previous comparison</dd>
            <dt><kbd class="rounded border border-line bg-canvas px-2 py-1 font-mono">Esc</kbd></dt><dd>Exit review</dd>
          </dl>
        </div>

        <div class="mt-6 border-t border-line pt-5">
          <h3 class="text-xs font-semibold">Comparison cases</h3>
          <ul class="mt-3 max-h-72 space-y-2 overflow-y-auto pr-2">
            <li v-for="(item, index) in cases" :key="item.case_id">
              <button
                type="button"
                class="flex w-full items-center gap-2 border px-3 py-2 text-left font-mono text-[11px]"
                :class="caseIndex === index ? 'border-primary bg-[#F3F7FF] font-semibold text-primary' : 'border-transparent hover:bg-canvas'"
                @click="caseIndex = index"
              >
                <CheckCircle2 v-if="selections[item.case_id]" :size="15" :stroke-width="1.75" class="text-success" />
                <span v-else class="h-[15px] w-[15px] rounded-full border border-[#AAB3C0]" />
                {{ item.case_id }}
              </button>
            </li>
          </ul>
        </div>
      </aside>
    </div>
  </div>
</template>
