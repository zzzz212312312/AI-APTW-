<template>
  <div ref="el" class="chart"></div>
</template>

<script setup>
import * as echarts from 'echarts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  data: { type: Array, default: () => [] },
  color: { type: String, default: '#2563eb' },
  unit: { type: String, default: '' }
})

const el = ref(null)
let chart = null

function render() {
  if (!chart) return
  const points = props.data.map((item) => [item.timestamp * 1000, item.value])
  chart.setOption(
    {
      backgroundColor: 'transparent',
      grid: { left: 48, right: 14, top: 18, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#ffffff',
        borderColor: '#e2e8f0',
        textStyle: { color: '#1e293b', fontSize: 12 },
        valueFormatter: (value) => `${Number(value).toFixed(2)} ${props.unit}`
      },
      xAxis: {
        type: 'time',
        axisLabel: { color: '#64748b', fontSize: 10 },
        axisLine: { lineStyle: { color: '#e2e8f0' } },
        splitLine: { show: false }
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: '#64748b', fontSize: 10 },
        splitLine: { lineStyle: { color: '#eef2f7' } }
      },
      series: [
        {
          type: 'line',
          smooth: true,
          showSymbol: false,
          data: points,
          lineStyle: { color: props.color, width: 2 },
          itemStyle: { color: props.color },
          areaStyle: { color: props.color, opacity: 0.12 }
        }
      ]
    },
    true
  )
}

function resize() {
  chart?.resize()
}

onMounted(() => {
  chart = echarts.init(el.value)
  render()
  window.addEventListener('resize', resize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart?.dispose()
})

watch(() => props.data, render, { deep: true })
</script>
