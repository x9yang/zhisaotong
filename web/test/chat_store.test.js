import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick, watch } from 'vue'

import { useChatStore } from '../src/stores/chat.js'

test('assistant messages notify Vue when streamed content is appended', async () => {
  setActivePinia(createPinia())
  const chat = useChatStore()
  const observedContent = []
  const assistant = chat.addAssistantMessage('')

  watch(
    () => chat.messages[0]?.content,
    (content) => observedContent.push(content),
  )

  chat.appendToAssistant(assistant, '流式回答')
  await nextTick()

  assert.deepEqual(observedContent, ['流式回答'])
})
