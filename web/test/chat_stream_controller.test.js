import assert from 'node:assert/strict'
import test from 'node:test'
import { reactive } from 'vue'

import { useChatStreamController } from '../src/composables/chat_stream_controller.js'

test('stopping then immediately starting a new request keeps the new request loading after old finally', () => {
  const stream = useChatStreamController()
  const firstAssistant = reactive({ role: 'assistant', status: 'streaming' })
  const secondAssistant = reactive({ role: 'assistant', status: 'streaming' })
  const stopped = []

  const firstController = stream.begin(firstAssistant)
  assert.equal(stream.isLoading, true)
  assert.equal(stream.isStreaming, true)

  assert.equal(stream.stop((assistant) => {
    assistant.status = 'stopped'
    stopped.push(assistant)
  }), true)
  assert.equal(firstController.signal.aborted, true)
  assert.equal(stream.isLoading, false)
  assert.equal(stream.isStreaming, false)

  const secondController = stream.begin(secondAssistant)
  assert.equal(stream.isLoading, true)
  assert.equal(stream.activeAssistant, secondAssistant)
  assert.equal(stream.finish(firstController), false)
  assert.equal(stream.isLoading, true)
  assert.equal(stream.activeAssistant, secondAssistant)

  assert.equal(stream.finish(secondController), true)
  assert.equal(stream.isLoading, false)
  assert.equal(stream.activeAssistant, null)
  assert.deepEqual(stopped, [firstAssistant])
})

test('stop is unavailable after the active assistant leaves streaming state', () => {
  const stream = useChatStreamController()
  const assistant = reactive({ role: 'assistant', status: 'streaming' })
  stream.begin(assistant)
  assistant.status = 'completed'

  assert.equal(stream.isStreaming, false)
  assert.equal(stream.stop(() => assert.fail('must not stop')), false)
  assert.equal(stream.isLoading, true)
})
