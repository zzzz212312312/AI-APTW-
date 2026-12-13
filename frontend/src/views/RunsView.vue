<template>
  <div>
    <div class="page-head">
      <div>
        <h1>执行中心</h1>
        <div class="muted">发起压测、跟踪状态，每 3 秒自动刷新</div>
      </div>
      <div class="row">
        <button class="btn" @click="loadRuns">刷新</button>
        <button class="btn btn-primary" @click="openCreate">发起压测</button>
      </div>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="!projects.length" class="alert alert-info">
      还没有项目，请先到 <RouterLink to="/scenarios">场景管理</RouterLink> 创建项目、环境和场景。
    </div>

    <div v-if="showCreate" class="card">
      <div class="card-title">
        <span>发起压测</span>
        <button class="btn" @click="showCreate = false">收起</button>
      </div>
      <div class="row">
        <div class="field">
          场景
          <select v-model="form.scenario_id" class="select" @change="onScenarioChange">
            <option v-for="item in scenarios" :key="item.id" :value="item.id">
              {{ item.name }}
            </option>
          </select>
        </div>
        <div class="field">
          环境
          <select v-model="form.environment_id" class="select">
            <option v-for="item in environments" :key="item.id" :value="item.id">
              {{ item.name }} · {{ item.base_url }}
            </option>
          </select>
        </div>
        <div class="field">
          任务名称
          <input
            v-model="form.name"
            class="input"
            placeholder="可选，如 登录接口-3线程"
          />
        </div>
        <div class="field">
          并发线程
          <input v-model.number="form.threads" class="input" type="number" min="1" />
        </div>
        <div class="field">
          Ramp-up(s)
          <input v-model.number="form.ramp" class="input" type="number" min="0" />
        </div>
        <div class="field">
          持续时间(s)
          <input v-model.number="form.duration" class="input" type="number" min="1" />
        </div>
        <button class="btn btn-primary" :disabled="creating" @click="submitRun">
          {{ creating ? '提交中…' : '开始压测' }}
        </button>
      </div>
    </div>

    <div class="card">
      <div class="card-title"><span>压测记录</span><span class="muted">{{ runs.length }} 条</span></div>
      <table v-if="runs.length" class="table">
        <thead>
          <tr>
            <th>任务</th>
            <th>场景</th>
            <th>状态</th>
            <th>参数</th>
            <th>开始时间</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="run in runs" :key="run.run_id">
            <td>
              <div>{{ run.name || '未命名任务' }}</div>
              <div class="mono muted">{{ run.run_id }}</div>
            </td>
            <td>{{ scenarioName(run.scenario_id) }}</td>
            <td><span class="badge" :class="`badge-${run.status}`">{{ run.status }}</span></td>
            <td class="muted">{{ paramText(run.params_json) }}</td>
            <td class="muted">{{ formatTime(run.started_at || run.created_at) }}</td>
            <td><RouterLink :to="`/runs/${run.run_id}`">查看 →</RouterLink></td>
          </tr>
        </tbody>
      </table>
      <div v-else class="empty">还没有压测记录，点右上角「发起压测」。</div>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, formatTime } from '../api'

const router = useRouter()

const runs = ref([])
const projects = ref([])
const projectId = ref(null)
const scenarios = ref([])
const environments = ref([])
const showCreate = ref(false)
const error = ref('')
const creating = ref(false)

const form = reactive({
  name: '',
  scenario_id: '',
  environment_id: '',
  threads: 5,
  ramp: 2,
  duration: 20
})

let timer = null

function paramText(params) {
  if (!params) return '-'
  return `${params.threads ?? '-'} 线程 / ${params.duration ?? '-'} 秒`
}

function scenarioName(id) {
  return scenarios.value.find((item) => item.id === id)?.name || `#${id}`
}

async function loadProjects() {
  projects.value = await api.projects()
  if (!projectId.value && projects.value.length) {
    projectId.value = projects.value[0].id
  }
}

async function loadResources() {
  if (!projectId.value) return
  scenarios.value = await api.scenarios(projectId.value)
  environments.value = await api.environments(projectId.value)
}

async function loadRuns() {
  if (!projectId.value) return
  try {
    const data = await api.runs({ project_id: projectId.value, size: 50 })
    runs.value = data.items
    error.value = ''
  } catch (err) {
    error.value = err.message
  }
}

function openCreate() {
  if (!scenarios.value.length || !environments.value.length) {
    error.value = '请先在场景管理页创建环境和场景'
    return
  }
  if (!form.scenario_id) {
    form.scenario_id = scenarios.value[0].id
    onScenarioChange()
  }
  if (!form.environment_id) {
    form.environment_id = environments.value[0].id
  }
  showCreate.value = true
}

function onScenarioChange() {
  const scenario = scenarios.value.find((item) => item.id === form.scenario_id)
  const params = scenario?.params_json || {}
  form.threads = params.threads ?? form.threads
  form.ramp = params.ramp ?? form.ramp
  form.duration = params.duration ?? form.duration
}

async function submitRun() {
  creating.value = true
  error.value = ''
  try {
    const run = await api.createRun({
      scenario_id: Number(form.scenario_id),
      environment_id: Number(form.environment_id),
      name: form.name.trim() || null,
      params: {
        threads: Number(form.threads),
        ramp: Number(form.ramp),
        duration: Number(form.duration)
      }
    })
    router.push(`/runs/${run.run_id}`)
  } catch (err) {
    error.value = err.message
  } finally {
    creating.value = false
  }
}

onMounted(async () => {
  try {
    await loadProjects()
    await loadResources()
    await loadRuns()
  } catch (err) {
    error.value = err.message
  }
  timer = setInterval(loadRuns, 3000)
})

onBeforeUnmount(() => clearInterval(timer))
</script>
