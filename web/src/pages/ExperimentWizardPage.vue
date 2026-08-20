<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleDollarSign,
  Clock3,
  FileText,
  FlaskConical,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  TriangleAlert,
  Users,
} from '@lucide/vue'

import { ApiError, api } from '@/api/client'
import { replayDataset } from '@/api/replaySeed'
import PageHeader from '@/components/PageHeader.vue'
import { useWorkspaceStore } from '@/stores/workspace'
import type { AdapterKind, CandidateSpec, ExperimentSpec } from '@/types/api'

const router = useRouter()
const store = useWorkspaceStore()
const currentStep = ref(1)
const createError = ref<string | null>(null)
const preflightResults = ref<Record<string, { valid: boolean; warnings: string[] }>>({})
const preflightLoading = ref(false)

function candidate(id: string, name: string, model: string, provider: string): CandidateSpec {
  return {
    id,
    name,
    adapter: 'openrouter',
    model,
    base_url: null,
    api_key_env: 'OPENROUTER_API_KEY',
    provider_order: [provider],
    parameters: {},
    structured_output: 'native_preferred',
    data_collection: 'deny',
    disable_cache: true,
    allow_fallbacks: false,
    timeout_seconds: 60,
    concurrency: 2,
  }
}

const draft = reactive<ExperimentSpec>({
  schema_version: 1,
  name: 'Retail Product Extraction',
  dataset_id: '',
  candidates: [
    candidate('gpt-4.1-mini', 'GPT-4.1 mini', 'openai/gpt-4.1-mini', 'OpenAI'),
    candidate('gemini-2.5-flash', 'Gemini 2.5 Flash', 'google/gemini-2.5-flash', 'Google'),
  ],
  protocol: {
    repeats_per_case: 3,
    warmup_requests_per_candidate: 1,
    concurrency_per_candidate: 2,
    random_seed: 42,
  },
  decision: {
    gates: {
      min_schema_pass_rate: 0.9,
      min_critical_rule_pass_rate: 0.9,
      min_coverage: 0.85,
      max_p95_latency_ms: 2000,
      max_cost_per_success_usd: 0.1,
    },
    objective: 'cost',
    tie_breakers: ['latency'],
  },
  human_review: false,
})

const datasetsQuery = useQuery({ queryKey: ['datasets'], queryFn: api.listDatasets })
const datasets = computed(() => {
  const remote = datasetsQuery.data.value?.list ?? []
  const local = store.datasets.filter((item) => !remote.some((remoteItem) => remoteItem.id === item.id))
  return [...local, ...remote]
})
const selectedDataset = computed(
  () => datasets.value.find((dataset) => dataset.id === draft.dataset_id) ?? null,
)
const scoredAttempts = computed(
  () => (selectedDataset.value?.case_count ?? 0) * draft.candidates.length * draft.protocol.repeats_per_case,
)
const warmups = computed(() => draft.candidates.length * draft.protocol.warmup_requests_per_candidate)

const createMutation = useMutation({
  mutationFn: async () => {
    const experiment = await api.createExperiment(structuredClone(draft))
    const run = await api.createRun(experiment.id)
    return { experiment, run }
  },
  onSuccess: async ({ experiment, run }) => {
    store.rememberExperiment(experiment)
    store.rememberRun(run)
    window.localStorage.removeItem('vlmforge-experiment-draft')
    await router.push(`/runs/${run.id}`)
  },
  onError: (error) => {
    createError.value = error instanceof Error ? error.message : 'Experiment creation failed.'
  },
})

function chooseAdapter(item: CandidateSpec, value: string): void {
  item.adapter = value as AdapterKind
  if (item.adapter === 'replay') {
    item.base_url = null
    item.api_key_env = null
  } else if (item.adapter === 'openrouter') {
    item.base_url = null
    item.api_key_env = 'OPENROUTER_API_KEY'
    item.provider_order = item.provider_order.length ? item.provider_order : ['OpenAI']
  } else {
    item.base_url = item.base_url || 'http://127.0.0.1:11434/v1'
    item.api_key_env = item.api_key_env || 'OPENAI_COMPATIBLE_API_KEY'
  }
}

function addCandidate(): void {
  const index = draft.candidates.length + 1
  draft.candidates.push(candidate(`candidate-${index}`, `Candidate ${index}`, '', ''))
}

function saveDraft(): void {
  window.localStorage.setItem('vlmforge-experiment-draft', JSON.stringify(draft))
  store.showNotice('Experiment draft saved in this browser.')
}

function loadDraft(): void {
  const saved = window.localStorage.getItem('vlmforge-experiment-draft')
  if (!saved) return
  try {
    Object.assign(draft, JSON.parse(saved) as ExperimentSpec)
    store.showNotice('Saved browser draft restored.')
  } catch {
    window.localStorage.removeItem('vlmforge-experiment-draft')
  }
}

function canContinue(): boolean {
  if (currentStep.value === 1) return Boolean(draft.dataset_id && draft.name.trim())
  if (currentStep.value === 2) {
    const ids = new Set(draft.candidates.map((item) => item.id))
    return draft.candidates.length > 0 && ids.size === draft.candidates.length && draft.candidates.every((item) => {
      if (!item.name || !item.model) return false
      if (item.adapter === 'openrouter' && !item.provider_order[0]) return false
      if (item.adapter === 'openai_compatible' && !item.base_url) return false
      if (item.adapter === 'replay' && !Array.isArray(item.parameters.replay_records)) return false
      return true
    })
  }
  return true
}

async function next(): Promise<void> {
  if (!canContinue()) return
  if (currentStep.value === 2) await preflightCandidates()
  if (currentStep.value < 4) currentStep.value += 1
}

async function preflightCandidates(): Promise<void> {
  preflightLoading.value = true
  const results: Record<string, { valid: boolean; warnings: string[] }> = {}
  try {
    await Promise.all(
      draft.candidates.map(async (item) => {
        const result = await api.preflightCandidate(item)
        results[item.id] = { valid: result.valid, warnings: result.warnings }
      }),
    )
    preflightResults.value = results
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === null && draft.candidates.every((item) => item.adapter === 'replay')) {
      preflightResults.value = Object.fromEntries(
        draft.candidates.map((item) => [item.id, { valid: true, warnings: ['Replay seed validated locally.'] }]),
      )
    } else {
      createError.value = error instanceof Error ? error.message : 'Candidate preflight failed.'
    }
  } finally {
    preflightLoading.value = false
  }
}

function useReplayDataset(): void {
  store.activateReplayMode('Loaded the explicit Replay dataset for experiment design.')
  draft.dataset_id = replayDataset.id
}

loadDraft()

watch(
  () => draft.protocol.concurrency_per_candidate,
  (value) => draft.candidates.forEach((item) => { item.concurrency = value }),
  { immediate: true },
)
</script>

<template>
  <div class="page min-h-screen">
    <PageHeader
      title="Create experiment"
      subtitle="Compare deployment candidates against one frozen dataset snapshot."
      :breadcrumbs="['Experiments', 'New']"
    >
      <template #actions>
        <button type="button" class="secondary-button hidden sm:inline-flex" @click="saveDraft">
          <Save :size="17" :stroke-width="1.75" /> Save draft
        </button>
        <button
          type="button"
          class="primary-button"
          :disabled="currentStep !== 4 || createMutation.isPending.value"
          data-testid="create-experiment"
          @click="createMutation.mutate()"
        >
          <CheckCircle2 :size="17" :stroke-width="1.75" />
          {{ createMutation.isPending.value ? 'Creating…' : 'Validate & create' }}
        </button>
      </template>
    </PageHeader>

    <div class="grid min-h-[calc(100vh-108px)] xl:grid-cols-[minmax(0,1fr)_400px]">
      <section class="min-w-0 border-r-0 border-line px-6 py-7 xl:border-r lg:px-8">
        <div class="mb-7 w-full overflow-x-auto border-b border-line pb-6">
          <ol class="flex min-w-[640px] items-center" aria-label="Experiment steps">
            <li v-for="(step, index) in ['Dataset', 'Candidates', 'Protocol', 'Decision']" :key="step" class="flex flex-1 items-center">
              <button
                type="button"
                class="flex items-center gap-3 text-sm font-medium"
                :class="currentStep === index + 1 ? 'text-primary' : index + 1 < currentStep ? 'text-ink' : 'text-muted'"
                @click="index + 1 < currentStep ? (currentStep = index + 1) : undefined"
              >
                <span
                  class="flex h-9 w-9 items-center justify-center rounded-full border text-sm font-semibold"
                  :class="currentStep === index + 1 ? 'border-primary bg-primary text-white' : index + 1 < currentStep ? 'border-success text-success' : 'border-[#AEB6C3]'"
                >
                  <Check v-if="index + 1 < currentStep" :size="17" :stroke-width="2" />
                  <span v-else>{{ index + 1 }}</span>
                </span>
                {{ step }}
              </button>
              <span v-if="index < 3" class="mx-5 h-px min-w-8 flex-1 bg-line" />
            </li>
          </ol>
        </div>

        <div v-if="createError" class="mb-5 flex gap-3 border border-[#F0C5C7] bg-[#FFF7F7] p-4 text-sm text-danger" role="alert">
          <TriangleAlert :size="18" :stroke-width="1.75" class="shrink-0" />
          <div>
            {{ createError }}
            <button
              v-if="createError.includes('fetch') || createError.includes('Failed')"
              type="button"
              class="ml-2 font-semibold underline"
              @click="useReplayDataset"
            >
              Use Replay design seed
            </button>
          </div>
        </div>

        <div v-if="currentStep === 1" class="max-w-4xl" data-testid="wizard-step-dataset">
          <h2 class="text-lg font-semibold">Dataset snapshot</h2>
          <p class="mt-1 text-sm text-muted">Choose the exact content digest this experiment will freeze.</p>
          <div class="mt-6 grid gap-5">
            <label>
              <span class="field-label">Experiment name</span>
              <input v-model="draft.name" class="input" maxlength="160" />
            </label>
            <label>
              <span class="field-label">Dataset snapshot</span>
              <select v-model="draft.dataset_id" class="select" data-testid="dataset-select">
                <option value="" disabled>Select an imported dataset</option>
                <option v-for="dataset in datasets" :key="dataset.id" :value="dataset.id">
                  {{ dataset.name }}@{{ dataset.version }} · {{ dataset.case_count }} cases
                </option>
              </select>
            </label>
            <div v-if="!datasets.length" class="border border-[#C9DAFF] bg-[#F3F7FF] p-4 text-sm">
              No imported dataset is available.
              <button type="button" class="ml-1 font-semibold text-primary underline" @click="useReplayDataset">Load Replay dataset</button>
              or <RouterLink to="/datasets" class="font-semibold text-primary underline">import a ZIP</RouterLink>.
            </div>
            <dl v-if="selectedDataset" class="grid gap-4 border-y border-line py-4 sm:grid-cols-3">
              <div><dt class="text-xs text-muted">Cases</dt><dd class="mt-1 font-mono font-semibold">{{ selectedDataset.case_count }}</dd></div>
              <div><dt class="text-xs text-muted">Version</dt><dd class="mt-1 font-mono font-semibold">{{ selectedDataset.version }}</dd></div>
              <div><dt class="text-xs text-muted">Digest</dt><dd class="mt-1 truncate font-mono text-xs font-semibold">{{ selectedDataset.digest }}</dd></div>
            </dl>
          </div>
        </div>

        <div v-else-if="currentStep === 2" data-testid="wizard-step-candidates">
          <div class="flex items-end justify-between gap-4">
            <div><h2 class="text-lg font-semibold">Deployment candidates</h2><p class="mt-1 text-sm text-muted">A candidate freezes model, adapter, provider route, and structured-output behavior.</p></div>
            <button type="button" class="secondary-button" @click="addCandidate"><Plus :size="17" :stroke-width="1.75" /> Add candidate</button>
          </div>
          <div class="mt-6 table-scroll">
            <table class="data-table min-w-[960px]">
              <thead><tr><th>Name / ID</th><th>Adapter</th><th>Model</th><th>Structured output</th><th>Route policy</th><th>Preflight</th><th /></tr></thead>
              <tbody>
                <tr v-for="(item, index) in draft.candidates" :key="item.id">
                  <td class="min-w-[180px]">
                    <input v-model="item.name" class="input h-9" aria-label="Candidate name" />
                    <input v-model="item.id" class="input mt-1 h-8 font-mono text-xs" aria-label="Candidate ID" />
                  </td>
                  <td><select :value="item.adapter" class="select h-9" @change="chooseAdapter(item, ($event.target as HTMLSelectElement).value)"><option value="replay">Replay</option><option value="openrouter">OpenRouter</option><option value="openai_compatible">OpenAI compatible</option></select></td>
                  <td class="min-w-[250px]">
                    <input v-model="item.model" class="input h-9 min-w-48 font-mono text-xs" aria-label="Model" placeholder="provider/model-id" />
                    <input v-if="item.adapter === 'openrouter'" v-model="item.provider_order[0]" class="input mt-1 h-8 font-mono text-xs" aria-label="Pinned provider" placeholder="Pinned provider, e.g. OpenAI" />
                    <input v-else-if="item.adapter === 'openai_compatible'" v-model="item.base_url" class="input mt-1 h-8 font-mono text-xs" aria-label="Base URL" placeholder="http://host:port/v1" />
                    <p v-else class="mt-1 max-w-64 text-[11px] leading-4 text-warning">
                      Replay requires recorded <code>parameters.replay_records</code>. Use the built-in Demo for zero-key execution.
                    </p>
                  </td>
                  <td><select v-model="item.structured_output" class="select h-9"><option value="native_preferred">Native preferred</option><option value="native_only">Native only</option><option value="prompt_only">Prompt only</option></select></td>
                  <td class="text-xs"><div>Fallbacks: <strong>{{ item.allow_fallbacks ? 'on' : 'off' }}</strong></div><div class="mt-1">Cache: <strong>{{ item.disable_cache ? 'off' : 'on' }}</strong></div></td>
                  <td><span v-if="preflightResults[item.id]?.valid" class="inline-flex items-center gap-1 text-xs font-semibold text-success"><CheckCircle2 :size="15" /> Valid</span><span v-else class="text-xs text-muted">Not run</span></td>
                  <td><button type="button" class="icon-button text-danger" :disabled="draft.candidates.length === 1" :aria-label="`Remove ${item.name}`" @click="draft.candidates.splice(index, 1)"><Trash2 :size="16" :stroke-width="1.75" /></button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-else-if="currentStep === 3" class="max-w-4xl" data-testid="wizard-step-protocol">
          <h2 class="text-lg font-semibold">Execution protocol</h2>
          <p class="mt-1 text-sm text-muted">Every value below is written into the immutable run snapshot.</p>
          <div class="mt-5 divide-y divide-line border-y border-line">
            <label class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Repetitions per case</span><input v-model.number="draft.protocol.repeats_per_case" class="input" type="number" min="1" max="20" /></label>
            <label class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Warm-up attempts</span><input v-model.number="draft.protocol.warmup_requests_per_candidate" class="input" type="number" min="0" max="10" /></label>
            <label class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Candidate concurrency</span><input v-model.number="draft.protocol.concurrency_per_candidate" class="input" type="number" min="1" max="32" /></label>
            <label class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Random seed</span><input v-model.number="draft.protocol.random_seed" class="input font-mono" type="number" /></label>
            <div class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Disable response cache</span><span class="inline-flex items-center gap-2 text-sm text-success"><CheckCircle2 :size="17" /> Required for comparable runs</span></div>
            <div class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Pin provider route</span><span class="inline-flex items-center gap-2 text-sm text-success"><CheckCircle2 :size="17" /> Fallbacks disabled</span></div>
            <label class="grid items-center gap-2 py-3 sm:grid-cols-[280px_minmax(0,1fr)]"><span class="text-sm font-medium">Per-attempt timeout</span><div class="relative"><input v-model.number="draft.candidates[0]!.timeout_seconds" class="input pr-10" type="number" min="1" max="600" /><span class="absolute right-3 top-2.5 text-xs text-muted">s</span></div></label>
          </div>
        </div>

        <div v-else class="max-w-4xl" data-testid="wizard-step-decision">
          <h2 class="text-lg font-semibold">Decision gates</h2>
          <p class="mt-1 text-sm text-muted">Candidates must pass every configured gate before Pareto analysis.</p>
          <div class="mt-5 grid gap-x-6 gap-y-5 sm:grid-cols-2">
            <label><span class="field-label">Minimum schema pass rate</span><input v-model.number="draft.decision.gates.min_schema_pass_rate" class="input" type="number" min="0" max="1" step="0.01" /></label>
            <label><span class="field-label">Minimum critical-rule pass</span><input v-model.number="draft.decision.gates.min_critical_rule_pass_rate" class="input" type="number" min="0" max="1" step="0.01" /></label>
            <label><span class="field-label">Minimum coverage</span><input v-model.number="draft.decision.gates.min_coverage" class="input" type="number" min="0" max="1" step="0.01" /></label>
            <label><span class="field-label">Maximum P95 latency (ms)</span><input v-model.number="draft.decision.gates.max_p95_latency_ms" class="input" type="number" min="1" /></label>
            <label><span class="field-label">Maximum cost per success (USD)</span><input v-model.number="draft.decision.gates.max_cost_per_success_usd" class="input" type="number" min="0" step="0.001" /></label>
            <label><span class="field-label">Primary objective</span><select v-model="draft.decision.objective" class="select"><option value="cost">Lowest cost</option><option value="latency">Lowest latency</option><option value="quality">Highest quality</option></select></label>
          </div>
          <label class="mt-6 flex items-start justify-between gap-5 border-y border-line py-4">
            <span><span class="block text-sm font-semibold">Anonymous human review</span><span class="mt-1 block text-xs leading-5 text-muted">Pause LangGraph for a blind A/B comparison before applying final gates.</span></span>
            <input v-model="draft.human_review" type="checkbox" class="mt-1 h-5 w-5 accent-primary" />
          </label>
        </div>

        <div class="mt-8 flex items-center justify-between border-t border-line pt-5">
          <button type="button" class="secondary-button" :disabled="currentStep === 1" @click="currentStep -= 1"><ArrowLeft :size="17" :stroke-width="1.75" /> Back</button>
          <button v-if="currentStep < 4" type="button" class="primary-button" :disabled="!canContinue() || preflightLoading" data-testid="wizard-next" @click="next">
            {{ preflightLoading ? 'Preflighting…' : 'Continue' }} <ArrowRight :size="17" :stroke-width="1.75" />
          </button>
          <button v-else type="button" class="primary-button" :disabled="createMutation.isPending.value" @click="createMutation.mutate()"><CheckCircle2 :size="17" /> Create & run</button>
        </div>
      </section>

      <aside class="bg-white px-6 py-7 xl:sticky xl:top-0 xl:h-screen xl:px-8">
        <h2 class="text-base font-semibold">Run preview</h2>
        <dl class="mt-6 space-y-5">
          <div class="flex items-center gap-4"><FileText :size="20" :stroke-width="1.75" /><dt class="w-28 text-sm text-muted">Cases</dt><dd class="font-mono text-lg font-semibold">{{ selectedDataset?.case_count ?? 0 }}</dd></div>
          <div class="flex items-center gap-4"><Users :size="20" :stroke-width="1.75" /><dt class="w-28 text-sm text-muted">Candidates</dt><dd class="font-mono text-lg font-semibold">{{ draft.candidates.length }}</dd></div>
          <div class="flex items-center gap-4"><FlaskConical :size="20" :stroke-width="1.75" /><dt class="w-28 text-sm text-muted">Attempts</dt><dd class="font-mono text-lg font-semibold">{{ scoredAttempts }}</dd></div>
          <div class="flex items-center gap-4"><Clock3 :size="20" :stroke-width="1.75" /><dt class="w-28 text-sm text-muted">Warm-ups</dt><dd class="font-mono text-lg font-semibold">{{ warmups }}</dd></div>
          <div class="flex items-center gap-4"><CircleDollarSign :size="20" :stroke-width="1.75" /><dt class="w-28 text-sm text-muted">Cost</dt><dd class="text-sm font-semibold">Provider pricing required</dd></div>
        </dl>
        <div class="mt-7 border-t border-line pt-6">
          <div class="space-y-4 text-sm">
            <div class="flex items-center gap-3 text-success"><ShieldCheck :size="18" :stroke-width="1.75" /><span>Schema compatibility preflight</span></div>
            <div class="flex items-center gap-3 text-success"><ShieldCheck :size="18" :stroke-width="1.75" /><span>Provider routes pinned</span></div>
            <div class="flex items-center gap-3 text-success"><ShieldCheck :size="18" :stroke-width="1.75" /><span>Unsupported parameters rejected</span></div>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>
