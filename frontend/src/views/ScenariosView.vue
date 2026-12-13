<template>
  <div>
    <div class="page-head">
      <div>
        <h1>场景管理</h1>
        <div class="muted">项目、环境与 JMX 场景配置</div>
      </div>
      <button class="btn" @click="refresh">刷新</button>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="notice" class="alert alert-info">{{ notice }}</div>

    <div class="card">
      <div class="card-title"><span>项目</span></div>
      <div class="row">
        <select v-model="projectId" class="select" @change="loadResources">
          <option v-for="project in projects" :key="project.id" :value="project.id">
            {{ project.name }}
          </option>
        </select>
        <input v-model="projectForm.name" class="input" placeholder="新项目名称" />
        <input v-model="projectForm.description" class="input" placeholder="描述（可选）" />
        <button class="btn btn-primary" :disabled="!projectForm.name" @click="createProject">
          创建项目
        </button>
      </div>
    </div>

    <div v-if="projectId" class="grid-2" style="margin-top: 18px">
      <div class="card">
        <div class="card-title"><span>环境</span><span class="muted">{{ environments.length }} 个</span></div>
        <table v-if="environments.length" class="table">
          <thead>
            <tr><th>名称</th><th>Base URL</th><th>连通性</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in environments" :key="item.id">
              <td>{{ item.name }}</td>
              <td class="mono">{{ item.base_url }}</td>
              <td>
                <button
                  class="btn"
                  style="padding: 4px 10px; font-size: 12px"
                  :disabled="checkingEnvironmentId === item.id"
                  @click="checkEnvironment(item)"
                >
                  {{ checkingEnvironmentId === item.id ? '检查中…' : '检查' }}
                </button>
                <div v-if="environmentChecks[item.id]" style="margin-top: 8px; font-size: 12px">
                  <span
                    class="badge"
                    :class="environmentChecks[item.id].reachable
                      ? (environmentChecks[item.id].status < 300 ? 'badge-SUCCESS' : 'badge-WARN')
                      : 'badge-FAILED'"
                  >
                    {{ environmentChecks[item.id].reachable
                      ? 'HTTP ' + environmentChecks[item.id].status
                      : '不可达' }}
                  </span>
                  <span class="muted" style="margin-left: 6px">
                    {{ environmentChecks[item.id].latency_ms }} ms
                  </span>
                  <div v-if="environmentChecks[item.id].warning" class="muted" style="margin-top: 4px">
                    {{ environmentChecks[item.id].warning }}
                  </div>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else class="empty">还没有环境</div>
        <div class="divider"></div>
        <div class="row">
          <input v-model="envForm.name" class="input" placeholder="环境名，如 docker-local" />
          <input v-model="envForm.base_url" class="input" placeholder="https://your-site.example.com/app" />
          <button class="btn" :disabled="!envForm.name || !envForm.base_url" @click="createEnvironment">
            添加环境
          </button>
        </div>
        <div class="muted" style="margin-top: 8px; font-size: 12px">
          Docker 项目使用服务名和内部端口；本机项目使用 host.docker.internal；「我的站点」填写完整 HTTPS URL，可包含 Base Path，且公网压测不能依赖浏览器交互登录。
        </div>
      </div>

      <div class="card">
        <div class="card-title"><span>场景</span><span class="muted">{{ scenarios.length }} 个</span></div>
        <table v-if="scenarios.length" class="table">
          <thead>
            <tr><th>名称</th><th>默认参数</th><th>JMX</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="item in scenarios" :key="item.id">
              <td>{{ item.name }}</td>
              <td class="muted mono">{{ JSON.stringify(item.params_json) }}</td>
              <td>
                <span class="badge" :class="item.jmx_path ? 'badge-SUCCESS' : 'badge-PENDING'">
                  {{ item.jmx_path ? '已上传' : '未上传' }}
                </span>
              </td>
              <td>
                <label class="btn" style="padding: 4px 10px; font-size: 12px">
                  {{ uploadingId === item.id ? '上传中…' : '上传 JMX' }}
                  <input
                    type="file"
                    accept=".jmx"
                    hidden
                    @change="onUpload(item, $event)"
                  />
                </label>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else class="empty">还没有场景</div>
        <div class="divider"></div>
        <div class="row">
          <input v-model="scenarioForm.name" class="input" placeholder="场景名" />
          <input v-model.number="scenarioForm.threads" class="input" type="number" min="1" style="min-width: 90px" />
          <input v-model.number="scenarioForm.ramp" class="input" type="number" min="0" style="min-width: 90px" />
          <input v-model.number="scenarioForm.duration" class="input" type="number" min="1" style="min-width: 90px" />
          <button class="btn" :disabled="!scenarioForm.name" @click="createScenario">新建场景</button>
        </div>
        <div class="muted" style="margin-top: 8px; font-size: 12px">
          三个数字依次为：并发线程、Ramp-up 秒数、持续时间秒数。创建后记得上传 JMX。
          自定义 JMX 可使用 target_protocol、target_host、target_port、target_base_path 继承环境地址。
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'

import { api } from '../api'

const projects = ref([])
const projectId = ref(null)
const environments = ref([])
const scenarios = ref([])
const error = ref('')
const notice = ref('')
const uploadingId = ref(null)
const checkingEnvironmentId = ref(null)
const environmentChecks = reactive({})

const projectForm = reactive({ name: '', description: '' })
const envForm = reactive({ name: '', base_url: '' })
const scenarioForm = reactive({ name: '', threads: 5, ramp: 2, duration: 20 })

async function loadProjects() {
  projects.value = await api.projects()
  if (!projectId.value && projects.value.length) {
    projectId.value = projects.value[0].id
  }
}

async function loadResources() {
  if (!projectId.value) return
  environments.value = await api.environments(projectId.value)
  scenarios.value = await api.scenarios(projectId.value)
}

async function refresh() {
  try {
    await loadProjects()
    await loadResources()
    error.value = ''
  } catch (err) {
    error.value = err.message
  }
}

async function createProject() {
  try {
    const project = await api.createProject({
      name: projectForm.name,
      description: projectForm.description || null
    })
    projectForm.name = ''
    projectForm.description = ''
    await loadProjects()
    projectId.value = project.id
    await loadResources()
    notice.value = `项目 ${project.name} 已创建`
    error.value = ''
  } catch (err) {
    error.value = err.message
  }
}

async function createEnvironment() {
  try {
    await api.createEnvironment(projectId.value, {
      name: envForm.name,
      base_url: envForm.base_url
    })
    envForm.name = ''
    await loadResources()
    notice.value = '环境已创建'
    error.value = ''
  } catch (err) {
    error.value = err.message
  }
}

async function checkEnvironment(environment) {
  checkingEnvironmentId.value = environment.id
  try {
    environmentChecks[environment.id] = await api.checkEnvironment(environment.id)
    error.value = ''
  } catch (err) {
    error.value = err.message
  } finally {
    checkingEnvironmentId.value = null
  }
}

async function createScenario() {
  try {
    await api.createScenario({
      project_id: projectId.value,
      name: scenarioForm.name,
      params_json: {
        threads: Number(scenarioForm.threads),
        ramp: Number(scenarioForm.ramp),
        duration: Number(scenarioForm.duration)
      }
    })
    scenarioForm.name = ''
    await loadResources()
    notice.value = '场景已创建，请上传 JMX'
    error.value = ''
  } catch (err) {
    error.value = err.message
  }
}

async function onUpload(scenario, event) {
  const file = event.target.files[0]
  if (!file) return
  uploadingId.value = scenario.id
  try {
    const updated = await api.uploadJmx(scenario.id, file)
    // 先用上传接口的返回值就地更新，避免列表刷新慢或失败时看不到状态
    const index = scenarios.value.findIndex((item) => item.id === scenario.id)
    if (index >= 0) {
      scenarios.value[index] = updated
    }
    await loadResources()
    notice.value = `${scenario.name} 已上传 ${file.name}`
    error.value = ''
  } catch (err) {
    error.value = err.message
  } finally {
    uploadingId.value = null
    event.target.value = ''
  }
}

onMounted(refresh)
</script>
