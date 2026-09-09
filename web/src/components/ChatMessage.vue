<template>
  <div :class="['message', message.role]">
    <div class="avatar">
      {{ message.role === 'user' ? '👤' : '🤖' }}
    </div>
    <div class="bubble">
      <div class="content" v-html="renderContent(message.content)"></div>
      <div v-if="message.status === 'stopped'" class="status-hint">已停止生成</div>
      <div v-else-if="message.status === 'error'" class="status-hint error">生成未完成</div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  message: { type: Object, required: true },
})

function renderContent(text) {
  if (!text) return ''
  // 简单的 markdown 转换：换行、加粗、代码块
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/\n/g, '<br>')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/`(.*?)`/g, '<code>$1</code>')
}
</script>

<style scoped>
.message {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
  max-width: 80%;
}

.message.user {
  flex-direction: row-reverse;
  margin-left: auto;
}

.message.assistant {
  margin-right: auto;
}

.avatar {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  flex-shrink: 0;
  background: #e8e8e8;
}

.bubble {
  padding: 10px 16px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
}

.message.user .bubble {
  background: #667eea;
  color: #fff;
  border-bottom-right-radius: 4px;
}

.message.assistant .bubble {
  background: #fff;
  color: #333;
  border-bottom-left-radius: 4px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}

.content :deep(code) {
  background: rgba(0, 0, 0, 0.06);
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 13px;
}

.message.user .content :deep(code) {
  background: rgba(255, 255, 255, 0.2);
}

.status-hint {
  margin-top: 6px;
  color: #999;
  font-size: 12px;
}

.status-hint.error {
  color: #ff7875;
}
</style>
