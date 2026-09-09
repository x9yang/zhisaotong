<template>
  <div class="dashboard-layout">
    <Sidebar />
    <main class="dashboard-page">
      <section class="dashboard-header">
        <div>
          <p class="eyebrow">Admin Observability</p>
          <h1>评测与观测面板</h1>
        </div>
        <button class="refresh-btn" @click="loadDashboard" :disabled="loading">
          {{ loading ? '刷新中...' : '刷新' }}
        </button>
      </section>

      <p v-if="error" class="error">{{ error }}</p>

      <section class="metric-grid">
        <article class="metric-card">
          <span>总请求数</span>
          <strong>{{ summary.requests?.total ?? 0 }}</strong>
        </article>
        <article class="metric-card">
          <span>模型调用</span>
          <strong>{{ summary.model?.calls ?? 0 }}</strong>
        </article>
        <article class="metric-card">
          <span>RAG 检索</span>
          <strong>{{ summary.rag?.retrievals ?? 0 }}</strong>
        </article>
        <article class="metric-card">
          <span>缓存节省成本</span>
          <strong>{{ summary.cost?.cache_saved ?? 0 }}</strong>
        </article>
      </section>

      <section class="panel">
        <h2>最新评测结果</h2>
        <div v-if="!evalReport.available && evalReport.message" class="empty">{{ evalReport.message }}</div>
        <div v-else class="metric-grid compact">
          <article class="metric-card">
            <span>通过率</span>
            <strong>{{ percent(evalReport.summary?.pass_rate) }}</strong>
          </article>
          <article class="metric-card">
            <span>RAG 命中率</span>
            <strong>{{ percent(evalReport.rag?.retrieval_hit_rate) }}</strong>
          </article>
          <article class="metric-card">
            <span>路由准确率</span>
            <strong>{{ percent(evalReport.routing?.accuracy) }}</strong>
          </article>
          <article class="metric-card">
            <span>缓存命中率</span>
            <strong>{{ percent(evalReport.cache?.semantic_hit_rate) }}</strong>
          </article>
        </div>
      </section>

      <section class="panel">
        <h2>缓存治理实验</h2>
        <div class="metric-grid compact">
          <article class="metric-card">
            <span>LLM 调用降低</span>
            <strong>{{ fixed(evalReport.cache?.llm_call_reduction_percent) }}%</strong>
          </article>
          <article class="metric-card">
            <span>平均延迟降低</span>
            <strong>{{ fixed(evalReport.cache?.avg_latency_reduction_percent) }}%</strong>
          </article>
          <article class="metric-card">
            <span>错误复用次数</span>
            <strong>{{ evalReport.cache?.unsafe_reuse_count ?? 0 }}</strong>
          </article>
        </div>
      </section>

      <section class="panel">
        <h2>降级能力</h2>
        <table>
          <thead>
            <tr>
              <th>场景</th>
              <th>样例</th>
              <th>结果</th>
              <th>表现</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in evalReport.degradation?.scenarios || []" :key="item.case_id">
              <td>{{ item.scenario }}</td>
              <td>{{ item.case_id }}</td>
              <td>{{ item.passed ? '通过' : '失败' }}</td>
              <td>{{ item.observed_behavior }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api'
import Sidebar from '../components/Sidebar.vue'

const loading = ref(false)
const error = ref('')
const summary = ref({})
const evalReport = ref({})

function percent(value) {
  if (typeof value !== 'number') return '0%'
  return `${Math.round(value * 1000) / 10}%`
}

function fixed(value) {
  if (typeof value !== 'number') return '0'
  return String(Math.round(value * 100) / 100)
}

async function loadDashboard() {
  loading.value = true
  error.value = ''
  try {
    const [summaryRes, evalRes] = await Promise.all([
      api.get('/api/admin/observability/summary'),
      api.get('/api/admin/eval/latest'),
    ])
    summary.value = summaryRes.data
    evalReport.value = evalRes.data
  } catch (err) {
    error.value = err.response?.data?.detail || err.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadDashboard)
</script>

<style scoped>
.dashboard-layout {
  display: flex;
  min-height: 100vh;
}

.dashboard-page {
  flex: 1;
  min-width: 0;
  padding: 32px;
  overflow-y: auto;
  background: #f7f8fb;
  color: #1f2937;
}

.dashboard-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
}

.eyebrow {
  margin: 0 0 6px;
  color: #64748b;
  font-size: 13px;
}

h1,
h2 {
  margin: 0;
}

.refresh-btn {
  border: 0;
  border-radius: 8px;
  padding: 10px 16px;
  color: #fff;
  background: #667eea;
  cursor: pointer;
}

.refresh-btn:disabled {
  cursor: default;
  opacity: 0.7;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.metric-grid.compact {
  margin-bottom: 0;
}

.metric-card,
.panel {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
}

.metric-card {
  padding: 18px;
}

.metric-card span {
  display: block;
  color: #64748b;
  font-size: 13px;
  margin-bottom: 8px;
}

.metric-card strong {
  font-size: 28px;
}

.panel {
  padding: 20px;
  margin-bottom: 24px;
}

.panel h2 {
  margin-bottom: 16px;
}

table {
  width: 100%;
  border-collapse: collapse;
}

th,
td {
  border-top: 1px solid #e5e7eb;
  padding: 12px 8px;
  text-align: left;
  vertical-align: top;
}

th {
  color: #64748b;
  font-weight: 600;
}

.error {
  color: #b91c1c;
}

.empty {
  color: #64748b;
}

@media (max-width: 720px) {
  .dashboard-layout {
    flex-direction: column;
  }

  .dashboard-page {
    padding: 18px;
  }

  .dashboard-header {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
