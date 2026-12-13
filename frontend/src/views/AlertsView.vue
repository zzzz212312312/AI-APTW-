<template>
  <div>
    <div class="page-head">
      <div>
        <h1>告警中心</h1>
        <div class="muted">配置飞书通知规则，追踪每一次告警评估与发送结果</div>
      </div>
      <button class="btn" :disabled="loading" @click="refresh">
        {{ loading ? '刷新中…' : '刷新' }}
      </button>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="notice" class="alert alert-info">{{ notice }}</div>

    <div class="card">
      <div class="card-title"><span>告警规则</span><span class="muted">{{ rules.length }} 条</span></div>
      <div class="row" style="margin-bottom: 10px">
        <input v-model="form.name" class="input" placeholder="必填：规则名称，如登录场景告警" />
        <select v-model="form.scenario_id" class="select">
          <option value="">全部场景</option>
          <option v-for="item in scenarios" :key="item.id" :value="item.id">
            {{ item.name }}
          </option>
        </select>
        <select v-model="form.min_level" class="select">
          <option value="PASS">PASS / WARN / FAIL 都通知</option>
          <option value="WARN">WARN / FAIL 才通知</option>
          <option value="FAIL">仅 FAIL 通知</option>
        </select>
        <button class="btn btn-primary" :disabled="!form.name.trim() || creating" @click="createRule">
          {{ creating ? '创建中…' : '新建规则' }}
        </button>
      </div>
      <div class="muted" style="margin-bottom: 14px; font-size: 12px">
        压测成功后会自动生成报告并评估规则；同一规则对同一 Run 只发送一次，避免重复告警。
      </div>

      <div v-if="rules.length" class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>规则名称</th>
              <th>适用范围</th>
              <th>触发级别</th>
              <th>渠道</th>
              <th>状态</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="rule in rules" :key="rule.id">
              <td>{{ rule.name }}</td>
              <td>{{ scenarioName(rule.scenario_id) }}</td>
              <td><span class="badge" :class="`badge-${rule.min_level}`">{{ rule.min_level }}</span></td>
              <td>飞书群机器人</td>
              <td>
                <span class="badge" :class="rule.enabled ? 'badge-SUCCESS' : 'badge-PENDING'">
                  {{ rule.enabled ? '已启用' : '已停用' }}
                </span>
              </td>
              <td class="muted">{{ formatTime(rule.created_at) }}</td>
              <td>
                <div class="row" style="gap: 6px; flex-wrap: nowrap">
                  <button
                    class="btn"
                    style="padding: 4px 8px; font-size: 12px"
                    :disabled="busyRuleId === rule.id"
                    @click="toggleRule(rule)"
                  >
                    {{ rule.enabled ? '停用' : '启用' }}
                  </button>
                  <button
                    class="btn btn-danger"
                    style="padding: 4px 8px; font-size: 12px"
                    :disabled="busyRuleId === rule.id"
                    @click="deleteRule(rule)"
                  >
                    删除
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="empty">还没有告警规则，先在上方创建一条。</div>
    </div>

    <div class="card">
      <div class="card-title"><span>告警事件</span><span class="muted">最近 {{ events.length }} 条</span></div>
      <div v-if="events.length" class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>时间</th>
              <th>来源</th>
              <th>级别</th>
              <th>标题</th>
              <th>Run ID</th>
              <th>发送状态</th>
              <th>内容与错误</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="event in events" :key="event.id">
              <td class="muted">{{ formatTime(event.created_at) }}</td>
              <td>{{ event.source === 'infra' ? '基础设施' : '压测门禁' }}</td>
              <td><span class="badge" :class="`badge-${event.level}`">{{ event.level }}</span></td>
              <td>{{ event.title }}</td>
              <td>
                <RouterLink v-if="event.run_id" class="mono" :to="`/runs/${event.run_id}`">
                  {{ event.run_id }}
                </RouterLink>
                <span v-else class="muted">—</span>
              </td>
              <td><span class="badge" :class="`badge-${event.status}`">{{ event.status }}</span></td>
              <td>
                <details v-if="event.content">
                  <summary>查看消息</summary>
                  <pre class="event-content">{{ event.content }}</pre>
                  <div v-if="event.error" style="color: var(--danger); margin-top: 6px">
                    {{ event.error }}
                  </div>
                </details>
                <span v-else>{{ event.error || '-' }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="empty">
        还没有告警事件。压测成功后会记录门禁评估结果，Prometheus 触发的实例/资源告警也会记录在这里。
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'

import { api, formatTime } from '../api'

const rules = ref([])
const events = ref([])
const scenarios = ref([])
const loading = ref(false)
const creating = ref(false)
const busyRuleId = ref(null)
const error = ref('')
const notice = ref('')

const form = reactive({ name: '', scenario_id: '', min_level: 'WARN' })

function scenarioName(id) {
  if (id === null || id === undefined) return '全部场景'
  return scenarios.value.find((item) => item.id === id)?.name || `场景 #${id}`
}

async function refresh() {
  loading.value = true
  try {
    const projects = await api.projects()
    const [ruleData, eventData, scenarioGroups] = await Promise.all([
      api.alertRules(),
      api.alertEvents(),
      Promise.all(projects.map((project) => api.scenarios(project.id)))
    ])
    rules.value = ruleData
    events.value = eventData
    scenarios.value = scenarioGroups.flat()
    error.value = ''
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

async function createRule() {
  const name = form.name.trim()
  if (!name) return

  creating.value = true
  error.value = ''
  notice.value = ''
  try {
    const created = await api.createAlertRule({
      name,
      scenario_id: form.scenario_id === '' ? null : Number(form.scenario_id),
      min_level: form.min_level,
      enabled: true
    })
    rules.value.unshift(created)
    form.name = ''
    notice.value = `规则「${created.name}」已创建，将在后续成功压测后生效`
  } catch (err) {
    error.value = err.message
  } finally {
    creating.value = false
  }
}

async function toggleRule(rule) {
  busyRuleId.value = rule.id
  error.value = ''
  notice.value = ''
  try {
    const updated = await api.updateAlertRule(rule.id, { enabled: !rule.enabled })
    const index = rules.value.findIndex((item) => item.id === rule.id)
    if (index >= 0) rules.value[index] = updated
    notice.value = `规则「${rule.name}」已${updated.enabled ? '启用' : '停用'}`
  } catch (err) {
    error.value = err.message
  } finally {
    busyRuleId.value = null
  }
}

async function deleteRule(rule) {
  if (!window.confirm(`确定删除规则「${rule.name}」吗？该规则的发送事件也会一并删除。`)) return

  busyRuleId.value = rule.id
  error.value = ''
  notice.value = ''
  try {
    await api.deleteAlertRule(rule.id)
    rules.value = rules.value.filter((item) => item.id !== rule.id)
    events.value = events.value.filter((item) => item.rule_id !== rule.id)
    notice.value = `规则「${rule.name}」已删除`
  } catch (err) {
    error.value = err.message
  } finally {
    busyRuleId.value = null
  }
}

onMounted(refresh)
</script>
