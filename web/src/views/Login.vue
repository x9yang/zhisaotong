<template>
  <div class="login-page">
    <div class="login-card">
      <h1>MultiMindAgent</h1>
      <p class="subtitle">扫地机器人智能客服系统</p>

      <div class="tabs">
        <button :class="{ active: tab === 'login' }" @click="tab = 'login'">登录</button>
        <button :class="{ active: tab === 'register' }" @click="tab = 'register'">注册</button>
      </div>

      <div v-if="error" class="error">{{ error }}</div>

      <!-- 登录表单 -->
      <form v-if="tab === 'login'" @submit.prevent="handleLogin">
        <input v-model="username" type="text" placeholder="用户名" required />
        <input v-model="password" type="password" placeholder="密码" required />
        <button type="submit" :disabled="loading">登录</button>
      </form>

      <!-- 注册表单 -->
      <form v-else @submit.prevent="handleRegister">
        <input v-model="regUsername" type="text" placeholder="用户名" required />
        <input v-model="regEmail" type="email" placeholder="邮箱（可选）" />
        <input v-model="regPassword" type="password" placeholder="密码" required />
        <input v-model="regPassword2" type="password" placeholder="确认密码" required />
        <button type="submit" :disabled="loading">注册</button>
      </form>

      <div class="divider"><span>或</span></div>

      <button class="github-btn" @click="handleGithub">使用 GitHub 登录</button>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import api from '../api'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const tab = ref('login')
const loading = ref(false)
const error = ref('')

const username = ref('')
const password = ref('')
const regUsername = ref('')
const regEmail = ref('')
const regPassword = ref('')
const regPassword2 = ref('')

onMounted(async () => {
  // 处理 GitHub OAuth 回调（后端重定向带回 token）
  const token = route.query.token
  if (token) {
    const username = route.query.username || ''
    const role = route.query.role || 'user'
    auth.setAuth(token, { username, role })
    router.replace('/')
    return
  }
  const err = route.query.error
  if (err) {
    error.value = err === 'github_failed' ? 'GitHub 授权失败' : '用户创建失败'
  }
})

async function handleLogin() {
  error.value = ''
  loading.value = true
  try {
    await auth.login(username.value, password.value)
    router.push('/')
  } catch (e) {
    error.value = e.response?.data?.detail || '登录失败'
  } finally {
    loading.value = false
  }
}

async function handleRegister() {
  error.value = ''
  if (regPassword.value !== regPassword2.value) {
    error.value = '两次密码不一致'
    return
  }
  loading.value = true
  try {
    await auth.register(regUsername.value, regPassword.value, regEmail.value || undefined)
    router.push('/')
  } catch (e) {
    error.value = e.response?.data?.detail || '注册失败'
  } finally {
    loading.value = false
  }
}

async function handleGithub() {
  try {
    const res = await api.get('/api/auth/github/url')
    window.location.href = res.data.url
  } catch (e) {
    error.value = 'GitHub OAuth 未配置'
  }
}
</script>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100vh;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}

.login-card {
  background: #fff;
  border-radius: 12px;
  padding: 40px;
  width: 380px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
}

h1 {
  text-align: center;
  margin-bottom: 4px;
  color: #333;
}

.subtitle {
  text-align: center;
  color: #999;
  margin-bottom: 24px;
  font-size: 14px;
}

.tabs {
  display: flex;
  margin-bottom: 20px;
  border-bottom: 2px solid #eee;
}

.tabs button {
  flex: 1;
  padding: 10px;
  background: none;
  border: none;
  cursor: pointer;
  font-size: 15px;
  color: #999;
  border-bottom: 2px solid transparent;
  margin-bottom: -2px;
  transition: all 0.2s;
}

.tabs button.active {
  color: #667eea;
  border-bottom-color: #667eea;
}

form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

input {
  padding: 10px 14px;
  border: 1px solid #ddd;
  border-radius: 8px;
  font-size: 14px;
  outline: none;
  transition: border-color 0.2s;
}

input:focus {
  border-color: #667eea;
}

button[type='submit'] {
  padding: 10px;
  background: #667eea;
  color: #fff;
  border: none;
  border-radius: 8px;
  font-size: 15px;
  cursor: pointer;
  transition: background 0.2s;
}

button[type='submit']:hover {
  background: #5a6fd6;
}

button[type='submit']:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.error {
  background: #fff2f0;
  color: #ff4d4f;
  padding: 8px 12px;
  border-radius: 6px;
  margin-bottom: 12px;
  font-size: 13px;
}

.divider {
  text-align: center;
  margin: 20px 0;
  position: relative;
}

.divider::before {
  content: '';
  position: absolute;
  top: 50%;
  left: 0;
  right: 0;
  height: 1px;
  background: #eee;
}

.divider span {
  background: #fff;
  padding: 0 12px;
  color: #999;
  font-size: 13px;
  position: relative;
}

.github-btn {
  width: 100%;
  padding: 10px;
  background: #24292e;
  color: #fff;
  border: none;
  border-radius: 8px;
  font-size: 14px;
  cursor: pointer;
  transition: background 0.2s;
}

.github-btn:hover {
  background: #2f363d;
}
</style>
