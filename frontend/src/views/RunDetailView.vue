<template>
  <div>
    <div class="page-head">
      <div>
        <div class="muted" style="margin-bottom: 6px">
          <RouterLink to="/runs">← 返回执行中心</RouterLink>
        </div>
        <h1 style="font-size: 19px">{{ (run && run.name) || runId }}</h1>
        <div v-if="run && run.name" class="mono muted" style="margin-top: 4px">{{ runId }}</div>
        <div class="row" style="margin-top: 8px">
          <span v-if="run" class="badge" :class="`badge-${run.status}`">{{ run.status }}</span>
          <span class="muted" v-if="run">{{ formatTime(run.started_at || run.created_at) }}</span>
        </div>
      </div>
      <div class="row">
        <button v-if="run && (run.status === 'RUNNING' || run.status === 'PENDING')" class="btn btn-danger" @click="abortRun">
          中止任务
        </button>
      </div>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="notice" class="alert alert-info">{{ notice }}</div>
    <div v-if="phase3Error" class="alert alert-error">{{ phase3Error }}</div>
    <div v-if="run && run.error_message" class="alert alert-error">
      失败原因：{{ run.error_message }}
    </div>
    <div v-if="run && (run.status === 'RUNNING' || run.status === 'PENDING')" class="alert alert-info">
      压测执行中，每 3 秒自动刷新指标与日志。
    </div>

    <div v-if="summary" class="grid-3" style="margin-bottom: 18px">
      <div class="stat"><div class="label">TPS</div><div class="value">{{ summary.tps_avg }}</div></div>
      <div class="stat"><div class="label">平均响应 (ms)</div><div class="value">{{ summary.rt_avg }}</div></div>
      <div class="stat"><div class="label">P95 (ms)</div><div class="value">{{ summary.rt_p95 }}</div></div>
      <div class="stat"><div class="label">P99 (ms)</div><div class="value">{{ summary.rt_p99 }}</div></div>
      <div class="stat"><div class="label">错误率</div><div class="value">{{ (Number(summary.error_rate) * 100).toFixed(2) }}%</div></div>
      <div class="stat"><div class="label">样本数</div><div class="value">{{ summary.total_samples }}</div></div>
    </div>

    <div v-if="run && run.status === 'SUCCESS'" class="card">
      <div class="card-title">
        <span>基线与结果对比</span>
        <span class="muted">稳定段：跳过 Ramp-up，取时间轴后 70%</span>
      </div>
      <div class="row" style="margin-bottom: 14px; align-items: flex-end">
        <div class="field">
          对比基线
          <select
            v-model.number="baselineId"
            class="select"
            :disabled="comparing || !baselines.length"
            @change="compareRun"
          >
            <option v-if="!baselines.length" value="">暂无基线</option>
            <option v-for="item in baselines" :key="item.id" :value="item.id">
              {{ item.name }} · {{ baselineParams(item) }}
            </option>
          </select>
        </div>
        <button class="btn" :disabled="!baselineId || comparing" @click="compareRun">
          {{ comparing ? '对比中…' : '重新对比' }}
        </button>
        <span style="flex: 1"></span>
        <input
          v-model="baselineName"
          class="input"
          placeholder="新基线名称，如 login-v1"
          @keyup.enter="createBaseline"
        />
        <button
          class="btn"
          :disabled="!baselineName.trim() || creatingBaseline"
          @click="createBaseline"
        >
          {{ creatingBaseline ? '保存中…' : '将本次设为基线' }}
        </button>
      </div>

      <div v-if="compareError" class="alert alert-error">{{ compareError }}</div>
      <div v-else-if="comparison">
        <div class="row" style="margin-bottom: 12px">
          <span class="badge" :class="`badge-${comparison.verdict}`">
            结论 {{ comparison.verdict }}
          </span>
          <span>基线：{{ comparison.baseline_name }}</span>
          <RouterLink :to="`/runs/${comparison.baseline_run_id}`">
            查看基线任务 →
          </RouterLink>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>指标</th>
                <th>基线</th>
                <th>本次</th>
                <th>相对变化</th>
                <th>判定</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in comparison.diffs" :key="item.metric">
                <td>{{ item.label }}</td>
                <td>{{ formatDiffValue(item, 'baseline') }}</td>
                <td>{{ formatDiffValue(item, 'current') }}</td>
                <td class="mono">{{ formatDelta(item) }}</td>
                <td><span class="badge" :class="`badge-${item.status}`">{{ item.status }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-if="comparison.reasons.length" class="reason-list">
          <li v-for="reason in comparison.reasons" :key="reason">{{ reason }}</li>
        </ul>
        <div v-else class="muted" style="margin-top: 12px">六项指标均在门禁阈值内。</div>
      </div>
      <div v-else-if="!baselines.length" class="empty">
        还没有基线。输入名称，将本次成功任务保存为后续压测的对比基准。
      </div>
      <div v-else-if="!comparing" class="empty">选择基线后点击「重新对比」。</div>
    </div>

    <div v-if="run && run.status === 'SUCCESS'" class="card">
      <div class="card-title"><span>测试报告</span><span class="muted">HTML + JSON 已归档</span></div>
      <div class="row">
        <button class="btn btn-primary" :disabled="generatingReport" @click="generateReport">
          {{ generatingReport ? '生成中…' : '按所选基线生成报告' }}
        </button>
        <a
          v-if="report && report.download_url"
          class="btn"
          :href="report.download_url"
          :download="`perfpilot-${runId}.html`"
        >
          下载 HTML 报告
        </a>
        <span v-if="report && report.verdict" class="badge" :class="`badge-${report.verdict}`">
          {{ report.verdict }}
        </span>
      </div>
      <div v-if="report && report.generated_at" class="muted" style="margin-top: 10px; font-size: 12px">
        最近生成：{{ formatTime(report.generated_at) }}
      </div>
    </div>

    <div v-if="run && run.status === 'SUCCESS'" class="card">
      <div class="card-title">
        <span>AI 性能分析</span>
        <span class="muted">真实工具证据 · 最多 6 步</span>
      </div>
      <div class="row" style="margin-bottom: 14px">
        <button class="btn btn-primary" :disabled="generatingAI || loadingAI" @click="generateAIAnalysis">
          {{ generatingAI ? '分析中…' : (aiAnalysis ? '重新生成 AI 分析' : '开始 AI 分析') }}
        </button>
        <template v-if="aiAnalysis">
          <span class="badge" :class="aiAnalysis.source === 'deepseek' ? 'badge-PASS' : 'badge-WARN'">
            {{ aiAnalysis.source === 'deepseek' ? 'DeepSeek' : '规则降级' }}
          </span>
          <span class="badge" :class="`badge-${aiAnalysis.severity}`">{{ aiAnalysis.severity }}</span>
        </template>
      </div>
      <div v-if="aiError" class="alert alert-error">{{ aiError }}</div>
      <div v-if="generatingAI || loadingAI" class="empty">
        {{ generatingAI ? '正在调用只读工具并生成带证据的分析，请勿重复点击。' : '正在读取已归档分析…' }}
      </div>
      <div v-else-if="aiAnalysis">
        <div v-if="aiAnalysis.degraded" class="alert alert-info">{{ aiAnalysis.fallback_reason }}</div>
        <p class="ai-summary">{{ aiAnalysis.summary }}</p>
        <div class="muted ai-meta">
          {{ aiAnalysis.model }} · {{ formatTime(aiAnalysis.generated_at) }} ·
          Token {{ aiAnalysis.usage?.total_tokens ?? 0 }} ·
          模型耗时 {{ aiAnalysis.usage?.latency_ms ?? 0 }} ms
        </div>
        <div v-for="finding in aiAnalysis.findings" :key="finding.id" class="ai-finding">
          <div class="row" style="justify-content: space-between; margin-bottom: 8px">
            <strong>{{ finding.id }} · {{ finding.title }}</strong>
            <span class="badge" :class="`badge-${finding.severity}`">{{ finding.severity }}</span>
          </div>
          <p>{{ finding.detail }}</p>
          <p class="ai-recommendation">建议：{{ finding.recommendation }}</p>
          <details
            v-for="ref in finding.evidence_refs"
            :key="ref"
            class="evidence-item"
          >
            <summary>{{ ref }} · {{ aiAnalysis.evidence[ref]?.tool || '证据' }}</summary>
            <pre>{{ formatEvidence(ref) }}</pre>
          </details>
        </div>
      </div>
      <div v-else class="empty">尚未生成 AI 分析。点击按钮后才会调用模型，页面轮询不会自动重复调用。</div>
    </div>

    <div class="card">
      <div class="card-title"><span>实时指标</span><span class="muted">数据源 VictoriaMetrics</span></div>
      <div class="grid-3">
        <div>
          <div class="muted" style="margin-bottom: 6px">TPS</div>
          <MetricChart :data="series.tps" color="#2563eb" unit="req/s" />
        </div>
        <div>
          <div class="muted" style="margin-bottom: 6px">P95 (ms)</div>
          <MetricChart :data="series.rt_p95" color="#0ea5e9" unit="ms" />
        </div>
        <div>
          <div class="muted" style="margin-bottom: 6px">错误数 / 秒</div>
          <MetricChart :data="series.errors" color="#ef4444" unit="err" />
        </div>
      </div>
    </div>

    <div class="card" v-if="run">
      <div class="card-title"><span>执行参数</span></div>
      <div class="row mono muted">
        <span>线程 {{ run.params_json?.threads }}</span>
        <span>·</span>
        <span>Ramp-up {{ run.params_json?.ramp }}s</span>
        <span>·</span>
        <span>持续 {{ run.params_json?.duration }}s</span>
        <span>·</span>
        <span>结束于 {{ formatTime(run.finished_at) }}</span>
      </div>
    </div>

    <div class="card">
      <div class="card-title"><span>Runner 日志（尾部）</span><span class="muted">{{ logs.length }} 行</span></div>
      <pre v-if="logs.length" class="log-panel">{{ logs.join('\n') }}</pre>
      <div v-else class="empty">日志尚未生成</div>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import { api, formatTime } from '../api'
import MetricChart from '../components/MetricChart.vue'

const route = useRoute()
const runId = route.params.runId

const run = ref(null)
const summary = ref(null)
const logs = ref([])
const error = ref('')
const notice = ref('')
const phase3Error = ref('')
const baselines = ref([])
const baselineId = ref('')
const baselineName = ref('')
const comparison = ref(null)
const compareError = ref('')
const comparing = ref(false)
const creatingBaseline = ref(false)
const report = ref(null)
const generatingReport = ref(false)
const aiAnalysis = ref(null)
const aiError = ref('')
const loadingAI = ref(false)
const generatingAI = ref(false)
const series = reactive({ tps: [], rt_p95: [], errors: [] })

let timer = null
let phase3Loaded = false

async function loadSummary() {
  try {
    summary.value = await api.summary(runId)
  } catch (err) {
    summary.value = null
  }
}

async function loadLogs() {
  const data = await api.log(runId, 120)
  logs.value = data.lines || []
}

async function loadMetrics() {
  const metrics = ['tps', 'rt_p95', 'errors']
  const results = await Promise.all(
    metrics.map((metric) => api.metrics(runId, metric).catch(() => ({ series: [] })))
  )
  metrics.forEach((metric, index) => {
    series[metric] = results[index].series || []
  })
}

async function loadBaselines(preferredId = null) {
  if (!run.value) return
  try {
    baselines.value = await api.baselines(run.value.scenario_id, run.value.env_id)
    const selectedId = preferredId || baselineId.value
    baselineId.value = baselines.value.some((item) => item.id === selectedId)
      ? selectedId
      : baselines.value[0]?.id || ''
    if (!baselineName.value) {
      baselineName.value = suggestBaselineName()
    }
    phase3Error.value = ''
  } catch (err) {
    phase3Error.value = err.message
  }
}

function baselineParams(item) {
  const params = item.snapshot_json?.params || {}
  const threads = params.threads ?? '?'
  const duration = params.duration ?? '?'
  const suffix = item.run_id ? item.run_id.slice(-4) : ''
  return `${threads}线程/${duration}秒${suffix ? ` · ${suffix}` : ''}`
}

function suggestBaselineName() {
  const params = run.value?.params_json || {}
  const now = new Date()
  const pad = (value) => String(value).padStart(2, '0')
  const stamp = `${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`
  return `基线-${params.threads ?? '?'}线程-${params.duration ?? '?'}秒-${stamp}`
}

async function compareRun() {
  comparison.value = null
  compareError.value = ''
  if (!baselineId.value) return

  comparing.value = true
  try {
    comparison.value = await api.compare(runId, baselineId.value)
  } catch (err) {
    compareError.value = err.message
  } finally {
    comparing.value = false
  }
}

async function createBaseline() {
  const name = baselineName.value.trim()
  if (!name) return

  creatingBaseline.value = true
  phase3Error.value = ''
  notice.value = ''
  try {
    const created = await api.createBaseline(runId, name)
    baselineName.value = ''
    await loadBaselines(created.id)
    await compareRun()
    notice.value = `基线「${created.name}」已保存，并完成本次对比`
  } catch (err) {
    phase3Error.value = err.message
  } finally {
    creatingBaseline.value = false
  }
}

async function loadReport() {
  try {
    const data = await api.report(runId)
    report.value = {
      ...data,
      download_url: data.download_url || `/api/runs/${runId}/report/download`
    }
  } catch (err) {
    report.value = null
  }
}

async function generateReport() {
  generatingReport.value = true
  phase3Error.value = ''
  notice.value = ''
  try {
    report.value = await api.generateReport(runId, baselineId.value || null)
    notice.value = '测试报告已生成，可下载 HTML 文件归档或发送给团队'
  } catch (err) {
    phase3Error.value = err.message
  } finally {
    generatingReport.value = false
  }
}

async function loadAIAnalysis() {
  loadingAI.value = true
  try {
    aiAnalysis.value = await api.aiAnalysis(runId)
  } catch (err) {
    aiAnalysis.value = null
  } finally {
    loadingAI.value = false
  }
}

async function generateAIAnalysis() {
  generatingAI.value = true
  aiError.value = ''
  notice.value = ''
  try {
    aiAnalysis.value = await api.generateAIAnalysis(runId)
    notice.value = aiAnalysis.value.source === 'deepseek'
      ? 'AI 分析已生成并归档，所有结论均可展开核对证据'
      : '模型暂不可用，已生成带真实证据的本地规则分析'
  } catch (err) {
    aiError.value = err.message
  } finally {
    generatingAI.value = false
  }
}

function formatEvidence(ref) {
  const evidence = aiAnalysis.value?.evidence?.[ref]
  return evidence ? JSON.stringify(evidence, null, 2) : '证据不存在'
}

function formatDiffValue(item, key) {
  const value = item[key]
  if (value === null || value === undefined) return '-'
  if (item.metric === 'error_rate') return `${(Number(value) * 100).toFixed(2)}%`
  return Number(value).toFixed(2)
}

function formatDelta(item) {
  if (item.metric === 'error_rate') {
    if (item.delta === null || item.delta === undefined) return '-'
    const points = Number(item.delta) * 100
    return `${points > 0 ? '+' : ''}${points.toFixed(2)} pp`
  }
  if (item.delta_pct === null || item.delta_pct === undefined) return '-'
  const percent = Number(item.delta_pct) * 100
  return `${percent > 0 ? '+' : ''}${percent.toFixed(1)}%`
}

async function refresh() {
  try {
    run.value = await api.run(runId)
    await Promise.all([loadSummary(), loadLogs(), loadMetrics()])
    if (run.value.status === 'SUCCESS' && !phase3Loaded) {
      phase3Loaded = true
      await Promise.all([loadBaselines(), loadReport(), loadAIAnalysis()])
      if (baselineId.value) await compareRun()
    }
    error.value = ''
  } catch (err) {
    error.value = err.message
  }
}

async function abortRun() {
  if (!window.confirm('确定中止该压测任务吗？')) return
  try {
    run.value = await api.abortRun(runId)
  } catch (err) {
    error.value = err.message
  }
}

onMounted(async () => {
  await refresh()
  timer = setInterval(refresh, 3000)
})

onBeforeUnmount(() => clearInterval(timer))
</script>
