<template>
  <div class="sidebar">
    <div class="user-info">
      <div class="avatar">{{ auth.user?.username?.[0]?.toUpperCase() || '?' }}</div>
      <div class="name">{{ auth.user?.username }}</div>
      <div class="role">{{ auth.isAdmin ? '管理员' : '普通用户' }}</div>
    </div>

    <button class="new-chat" @click="chat.clear()">新对话</button>

    <RouterLink v-if="auth.isAdmin" class="admin-link" to="/admin">评测面板</RouterLink>
    <RouterLink class="admin-link secondary" to="/">返回对话</RouterLink>

    <button class="logout" @click="handleLogout">退出登录</button>

    <!-- 缓存统计 -->
    <div class="section" v-if="auth.isAdmin">
      <h4>缓存统计</h4>
      <div v-if="stats">
        <p>LLM: {{ stats.llm.llm_hits }}命中 / {{ stats.llm.llm_misses }}未中</p>
        <p>Embedding: {{ stats.embedding.hits }}命中 / {{ stats.embedding.misses }}未中</p>
      </div>
      <p v-else class="hint">加载中...</p>
    </div>

    <!-- 管理员：用户管理 -->
    <div class="section" v-if="auth.isAdmin">
      <h4>用户管理</h4>
      <div v-for="u in users" :key="u.id" class="user-row">
        <span>{{ u.username }} ({{ u.role }})</span>
        <button v-if="u.role === 'user'" @click="promote(u.id)">提升</button>
        <button v-else @click="demote(u.id)">降级</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useChatStore } from '../stores/chat'
import api from '../api'

const router = useRouter()
const auth = useAuthStore()
const chat = useChatStore()

const stats = ref(null)
const users = ref([])

onMounted(async () => {
  if (auth.isAdmin) {
    loadStats()
    loadUsers()
  }
})

async function loadStats() {
  try {
    const res = await api.get('/api/admin/cache-stats')
    stats.value = res.data
  } catch {}
}

async function loadUsers() {
  try {
    const res = await api.get('/api/admin/users')
    users.value = res.data
  } catch {}
}

async function promote(id) {
  await api.put(`/api/admin/users/${id}/role`, { role: 'admin' })
  loadUsers()
}

async function demote(id) {
  await api.put(`/api/admin/users/${id}/role`, { role: 'user' })
  loadUsers()
}

function handleLogout() {
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.sidebar {
  width: 240px;
  background: #1a1a2e;
  color: #eee;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  overflow-y: auto;
}

.user-info {
  text-align: center;
  padding-bottom: 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.1);
}

.user-info .avatar {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: #667eea;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: bold;
  margin: 0 auto 8px;
}

.user-info .name {
  font-size: 16px;
  font-weight: 600;
}

.user-info .role {
  font-size: 12px;
  color: #888;
  margin-top: 4px;
}

.new-chat, .logout, .admin-link {
  padding: 10px;
  border: none;
  border-radius: 8px;
  cursor: pointer;
  font-size: 14px;
  text-align: center;
  text-decoration: none;
}

.new-chat {
  background: #667eea;
  color: #fff;
}

.new-chat:hover {
  background: #5a6fd6;
}

.admin-link {
  background: rgba(102, 126, 234, 0.18);
  color: #dfe3ff;
}

.admin-link:hover {
  background: rgba(102, 126, 234, 0.28);
}

.admin-link.secondary {
  background: rgba(255, 255, 255, 0.08);
  color: #ccc;
}

.logout {
  background: rgba(255, 255, 255, 0.1);
  color: #ccc;
}

.logout:hover {
  background: rgba(255, 255, 255, 0.2);
}

.section {
  border-top: 1px solid rgba(255, 255, 255, 0.1);
  padding-top: 16px;
}

.section h4 {
  font-size: 14px;
  margin-bottom: 8px;
  color: #aaa;
}

.section p {
  font-size: 13px;
  color: #ccc;
  margin-bottom: 4px;
}

.hint {
  color: #666;
  font-size: 12px;
}

.user-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 4px 0;
  font-size: 13px;
}

.user-row button {
  background: rgba(255, 255, 255, 0.1);
  color: #ccc;
  border: none;
  padding: 2px 8px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 12px;
}

.user-row button:hover {
  background: rgba(255, 255, 255, 0.2);
}
</style>
