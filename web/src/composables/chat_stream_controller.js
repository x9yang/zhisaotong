import { computed, ref } from 'vue'

export function useChatStreamController() {
  const activeController = ref(null)
  const activeAssistant = ref(null)
  const isLoading = ref(false)
  const isStreaming = computed(() => activeAssistant.value?.status === 'streaming')

  function begin(assistant) {
    const controller = new AbortController()
    activeController.value = controller
    activeAssistant.value = assistant
    isLoading.value = true
    return controller
  }

  function stop(onStop) {
    const controller = activeController.value
    const assistant = activeAssistant.value
    if (!controller || !assistant || assistant.status !== 'streaming') return false

    controller.abort()
    onStop?.(assistant)
    isLoading.value = false
    return true
  }

  function finish(controller) {
    if (activeController.value !== controller) return false

    activeController.value = null
    activeAssistant.value = null
    isLoading.value = false
    return true
  }

  return {
    begin,
    stop,
    finish,
    get activeAssistant() { return activeAssistant.value },
    get isLoading() { return isLoading.value },
    get isStreaming() { return isStreaming.value },
  }
}
