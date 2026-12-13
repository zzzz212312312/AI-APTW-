const BASE = '/api'

async function request(path, options = {}) {
  const response = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  const body = await response.json().catch(() => ({ code: -1, message: '响应不是 JSON' }))
  if (!response.ok || body.code !== 0) {
    throw new Error(body.message || `请求失败 (${response.status})`)
  }
  return body.data
}

async function upload(path, file) {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(BASE + path, { method: 'POST', body: form })
  const body = await response.json()
  if (body.code !== 0) {
    throw new Error(body.message || '上传失败')
  }
  return body.data
}

export const api = {
  projects: () => request('/projects'),
  createProject: (data) =>
    request('/projects', { method: 'POST', body: JSON.stringify(data) }),
  environments: (projectId) => request(`/projects/${projectId}/environments`),
  createEnvironment: (projectId, data) =>
    request(`/projects/${projectId}/environments`, {
      method: 'POST',
      body: JSON.stringify(data)
    }),
  checkEnvironment: (environmentId) =>
    request(`/environments/${environmentId}/check`, { method: 'POST' }),
  scenarios: (projectId) => request(`/projects/${projectId}/scenarios`),
  createScenario: (data) =>
    request('/scenarios', { method: 'POST', body: JSON.stringify(data) }),
  uploadJmx: (scenarioId, file) => upload(`/scenarios/${scenarioId}/jmx`, file),
  runs: (params = {}) => {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== null && value !== undefined && value !== '') {
        query.set(key, value)
      }
    })
    return request(`/runs?${query.toString()}`)
  },
  run: (runId) => request(`/runs/${runId}`),
  createRun: (data) =>
    request('/runs', { method: 'POST', body: JSON.stringify(data) }),
  abortRun: (runId) => request(`/runs/${runId}/abort`, { method: 'POST' }),
  summary: (runId) => request(`/runs/${runId}/summary`),
  metrics: (runId, metric) => request(`/runs/${runId}/metrics?metric=${metric}`),
  log: (runId, lines = 100) => request(`/runs/${runId}/log?lines=${lines}`),
  baselines: (scenarioId, envId) =>
    request(`/baselines?scenario_id=${scenarioId}&env_id=${envId}`),
  createBaseline: (runId, name) =>
    request(`/runs/${runId}/baseline`, {
      method: 'POST',
      body: JSON.stringify({ name })
    }),
  compare: (runId, baselineId) =>
    request(`/runs/${runId}/compare?baseline_id=${baselineId}`),
  report: (runId) => request(`/runs/${runId}/report`),
  generateReport: (runId, baselineId) =>
    request(`/runs/${runId}/report${baselineId ? `?baseline_id=${baselineId}` : ''}`, {
      method: 'POST'
    }),
  aiAnalysis: (runId) => request(`/runs/${runId}/ai-analysis`),
  generateAIAnalysis: (runId) =>
    request(`/runs/${runId}/ai-analysis`, { method: 'POST' }),
  alertRules: () => request('/alert-rules'),
  createAlertRule: (data) =>
    request('/alert-rules', { method: 'POST', body: JSON.stringify(data) }),
  updateAlertRule: (ruleId, data) =>
    request(`/alert-rules/${ruleId}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteAlertRule: (ruleId) => request(`/alert-rules/${ruleId}`, { method: 'DELETE' }),
  alertEvents: (runId) =>
    request(`/alert-events?limit=100${runId ? `&run_id=${encodeURIComponent(runId)}` : ''}`)
}

export function formatTime(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

export function formatMetricTime(timestamp) {
  return new Date(timestamp * 1000).toLocaleTimeString('zh-CN', { hour12: false })
}
