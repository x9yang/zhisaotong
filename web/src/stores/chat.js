import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useChatStore = defineStore('chat', () => {
  const messages = ref([])
  const threadId = ref(crypto.randomUUID())
  const isLoading = ref(false)

  function addUserMessage(content, hasImage = false) {
    messages.value.push({
      role: 'user',
      content: hasImage ? `${content}\n\n📷 已上传故障图片` : content,
    })
  }

  function addAssistantMessage(content) {
    const message = { role: 'assistant', content, status: 'streaming' }
    messages.value.push(message)
    return messages.value[messages.value.length - 1]
  }

  function appendToLast(chunk) {
    const last = messages.value[messages.value.length - 1]
    if (last && last.role === 'assistant') {
      last.content += chunk
    }
  }

  function appendToAssistant(message, chunk) {
    if (message?.role === 'assistant' && message.status === 'streaming') {
      message.content += chunk
    }
  }

  function updateAssistantStatus(message, status) {
    if (message?.role === 'assistant' && message.status === 'streaming') {
      message.status = status
    }
  }

  function completeAssistantMessage(message) {
    updateAssistantStatus(message, 'completed')
  }

  function stopAssistantMessage(message) {
    updateAssistantStatus(message, 'stopped')
  }

  function failAssistantMessage(message) {
    updateAssistantStatus(message, 'error')
  }

  function lastAssistantMessage() {
    const last = messages.value[messages.value.length - 1]
    return last?.role === 'assistant' ? last : undefined
  }

  function completeLastAssistantMessage() {
    completeAssistantMessage(lastAssistantMessage())
  }

  function stopLastAssistantMessage() {
    stopAssistantMessage(lastAssistantMessage())
  }

  function failLastAssistantMessage() {
    failAssistantMessage(lastAssistantMessage())
  }

  function clear() {
    messages.value = []
    threadId.value = crypto.randomUUID()
  }

  return {
    messages,
    threadId,
    isLoading,
    addUserMessage,
    addAssistantMessage,
    appendToLast,
    appendToAssistant,
    completeAssistantMessage,
    stopAssistantMessage,
    failAssistantMessage,
    completeLastAssistantMessage,
    stopLastAssistantMessage,
    failLastAssistantMessage,
    clear,
  }
})
