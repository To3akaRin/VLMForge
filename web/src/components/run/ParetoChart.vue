<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import * as echarts from 'echarts/core'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart, ScatterChart } from 'echarts/charts'

import type { CandidateMetrics } from '@/types/api'

echarts.use([GridComponent, LegendComponent, TooltipComponent, CanvasRenderer, LineChart, ScatterChart])

const props = defineProps<{ candidates: CandidateMetrics[] }>()
const chartElement = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let observer: ResizeObserver | null = null

const colors = ['#0B5CFF', '#159455', '#8A3FD0', '#D58A00', '#D9363E']
const usable = computed(() => props.candidates.filter((item) => item.cost_per_success_usd != null))

function formatUsd(value: number | null): string {
  return value == null ? 'unknown' : `$${value < 0.01 ? value.toFixed(4) : value.toFixed(3)}`
}

function render(): void {
  if (!chartElement.value) return
  chart ??= echarts.init(chartElement.value, undefined, { renderer: 'canvas' })
  const series = usable.value.map((item, index) => ({
    name: item.name ?? item.candidate_id,
    type: 'scatter',
    symbolSize: Math.max(11, Math.min(30, (item.p95_latency_ms ?? 400) / 150)),
    data: [[item.cost_per_success_usd ?? 0.0001, item.quality]],
    itemStyle: {
      color: colors[index % colors.length],
      borderColor: item.pareto ? '#071827' : '#ffffff',
      borderWidth: item.pareto ? 2 : 1,
    },
    emphasis: { scale: 1.25 },
  }))
  const frontier = usable.value
    .filter((item) => item.pareto)
    .sort((a, b) => (a.cost_per_success_usd ?? 0) - (b.cost_per_success_usd ?? 0))
    .map((item) => [item.cost_per_success_usd ?? 0.0001, item.quality])

  chart.setOption({
    animationDuration: 420,
    grid: { left: 66, right: 28, top: 58, bottom: 58 },
    legend: {
      top: 8,
      right: 18,
      itemWidth: 9,
      itemHeight: 9,
      textStyle: { color: '#5D6675', fontSize: 11 },
    },
    tooltip: {
      trigger: 'item',
      backgroundColor: '#FFFFFF',
      borderColor: '#D9DEE7',
      borderWidth: 1,
      textStyle: { color: '#111827', fontSize: 12 },
      extraCssText: 'box-shadow: 0 12px 28px rgba(7,24,39,.12); border-radius: 8px;',
      formatter: (params: unknown) => {
        const entry = params as { seriesName: string }
        const item = usable.value.find((candidate) => (candidate.name ?? candidate.candidate_id) === entry.seriesName)
        if (!item) return ''
        return [
          `<strong>${entry.seriesName}</strong>`,
          `Quality&nbsp;&nbsp; ${item.quality.toFixed(3)}`,
          `Schema pass&nbsp;&nbsp; ${item.schema_pass_rate.toFixed(3)}`,
          `Critical rules&nbsp;&nbsp; ${item.critical_rule_pass_rate.toFixed(3)}`,
          `P95 latency&nbsp;&nbsp; ${Math.round(item.p95_latency_ms ?? 0)} ms`,
          `Cost / success&nbsp;&nbsp; ${formatUsd(item.cost_per_success_usd)}`,
          `Coverage&nbsp;&nbsp; ${item.coverage.toFixed(3)}`,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'log',
      name: 'Cost / success (USD)',
      nameLocation: 'middle',
      nameGap: 38,
      min: 0.001,
      max: Math.max(0.1, ...usable.value.map((item) => (item.cost_per_success_usd ?? 0.001) * 2)),
      axisLabel: { color: '#5D6675', fontSize: 11, formatter: (value: number) => `$${value}` },
      splitLine: { lineStyle: { color: '#E5E9F0', type: 'dashed' } },
      axisLine: { lineStyle: { color: '#BFC6D1' } },
    },
    yAxis: {
      type: 'value',
      name: 'Quality (0–1)',
      nameLocation: 'middle',
      nameGap: 44,
      min: Math.max(0, Math.min(...usable.value.map((item) => item.quality)) - 0.08),
      max: 1,
      axisLabel: { color: '#5D6675', fontSize: 11, formatter: (value: number) => value.toFixed(2) },
      splitLine: { lineStyle: { color: '#E5E9F0', type: 'dashed' } },
    },
    series: [
      ...series,
      {
        name: 'Pareto frontier',
        type: 'line',
        data: frontier,
        symbol: 'none',
        silent: true,
        lineStyle: { color: '#7C8593', width: 1.5, type: 'dashed' },
      },
    ],
  } as echarts.EChartsCoreOption)
}

onMounted(async () => {
  await nextTick()
  render()
  if (chartElement.value) {
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(chartElement.value)
  }
})

watch(() => props.candidates, render, { deep: true })

onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="chartElement" class="h-[330px] min-w-[660px] w-full" role="img" aria-label="Quality, cost, and latency Pareto chart" />
</template>
