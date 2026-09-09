<template>
  <div class="chat-layout">
    <!-- 侧边栏 -->
    <Sidebar />

    <!-- 主聊天区域 -->
    <div class="chat-main">
      <div class="chat-header">
        <h2>MultiMindAgent 智能客服</h2>
      </div>

      <!-- 消息列表 -->
      <div class="messages" ref="messagesRef">
        <div v-if="chat.messages.length === 0" class="empty">
          <p>有什么可以帮您的？</p>
        </div>
        <ChatMessage v-for="(msg, i) in chat.messages" :key="i" :message="msg" />
        <div v-if="stream.isLoading" class="typing">
          <span></span><span></span><span></span>
        </div>
      </div>

      <!-- 输入区域 -->
      <ChatInput
        @send="handleSend"
        @stop="stopGeneration"
        :disabled="stream.isLoading"
        :is-streaming="stream.isStreaming"
      />
    </div>
  </div>
</template>

<script setup>
import { ref, nextTick, watch } from 'vue'
import { useChatStore } from '../stores/chat'
import { useAuthStore } from '../stores/auth'
import Sidebar from '../components/Sidebar.vue'
import ChatMessage from '../components/ChatMessage.vue'
import ChatInput from '../components/ChatInput.vue'
import router from '../router'
import { runChatRequest } from '../services/chat_request'
import { useChatStreamController } from '../composables/chat_stream_controller'

const chat = useChatStore()
const auth = useAuthStore()
const messagesRef = ref(null)
const stream = useChatStreamController()

watch(chat.messages, () => {
  nextTick(() => {
    if (messagesRef.value) {
      messagesRef.value.scrollTop = messagesRef.value.scrollHeight
    }
  })
}, { deep: true })

function stopGeneration() {
  stream.stop((assistant) => chat.stopAssistantMessage(assistant))
}

async function handleSend({ message, imageBase64 }) {
  chat.addUserMessage(message, !!imageBase64)
  const assistant = chat.addAssistantMessage('')
  const controller = stream.begin(assistant)

  try {
    await runChatRequest({
      auth,
      router,
      token: auth.token,
      message,
      imageBase64,
      threadId: chat.threadId,
      signal: controller.signal,
      onContent(chunk) {
        chat.appendToAssistant(assistant, chunk)
      },
      onFail() {
        chat.failAssistantMessage(assistant)
      },
      onComplete() {
        chat.completeAssistantMessage(assistant)
      },
      onStop() {
        chat.stopAssistantMessage(assistant)
      },
    })
  } finally {
    stream.finish(controller)
  }
}
</script>

<style scoped>
.chat-layout {
  display: flex;
  height: 100vh;
}

.chat-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  background: #f5f5f5;
}

.chat-header {
  padding: 16px 24px;
  background: #fff;
  border-bottom: 1px solid #e8e8e8;
}

.chat-header h2 {
  font-size: 18px;
  font-weight: 600;
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 24px;
}

.empty {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #999;
  font-size: 16px;
}

.typing {
  display: flex;
  gap: 4px;
  padding: 12px 16px;
}

.typing span {
  width: 8px;
  height: 8px;
  background: #999;
  border-radius: 50%;
  animation: bounce 1.4s infinite ease-in-out;
}

.typing span:nth-child(1) { animation-delay: -0.32s; }
.typing span:nth-child(2) { animation-delay: -0.16s; }

@keyframes bounce {
  0%, 80%, 100% { transform: scale(0); }
  40% { transform: scale(1); }
}
</style>
