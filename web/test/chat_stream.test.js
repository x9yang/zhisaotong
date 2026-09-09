import assert from 'node:assert/strict'
import test from 'node:test'
import { createPinia, setActivePinia } from 'pinia'

import { consumeChatStream } from '../src/services/chat_stream.js'
import { useChatStore } from '../src/stores/chat.js'

const encoder = new TextEncoder()

function responseFromChunks(chunks, { onCancel } = {}) {
  return {
    body: new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
        controller.close()
      },
      cancel(reason) {
        onCancel?.(reason)
      },
    }),
  }
}

test('emits content from split SSE records and finishes only on DONE', async () => {
  const content = []
  let done = 0
  const response = responseFromChunks([
    'data: {"content":"Hel',
    'lo"}\n\ndata: {"content":" world"}\n\ndata: [DONE]\n\n',
  ])

  await consumeChatStream(response, {
    onContent(chunk) {
      content.push(chunk)
    },
    onDone() {
      done += 1
    },
  })

  assert.deepEqual(content, ['Hello', ' world'])
  assert.equal(done, 1)
})

test('reports an in-stream error without discarding earlier content', async () => {
  const content = []
  const errors = []
  const response = responseFromChunks([
    'data: {"content":"partial"}\n\ndata: {"error":"agent failed"}\n\ndata: [DONE]\n\n',
  ])

  await consumeChatStream(response, {
    onContent(chunk) {
      content.push(chunk)
    },
    onError(error) {
      errors.push(error)
    },
  })

  assert.deepEqual(content, ['partial'])
  assert.deepEqual(errors, ['agent failed'])
})

test('throws when the stream ends before DONE after emitting content', async () => {
  const content = []
  const response = responseFromChunks(['data: {"content":"partial"}\n\n'])

  await assert.rejects(
    consumeChatStream(response, {
      onContent(chunk) {
        content.push(chunk)
      },
    }),
    /ended before \[DONE\]/,
  )

  assert.deepEqual(content, ['partial'])
})

test('cancels the reader on abort without calling done or losing prior content', async () => {
  const abortController = new AbortController()
  const content = []
  let done = 0
  let cancelled = false
  const response = {
    body: new ReadableStream({
      start(streamController) {
        streamController.enqueue(encoder.encode('data: {"content":"first"}\n\n'))
      },
      pull() {},
      cancel() {
        cancelled = true
      },
    }),
  }

  await consumeChatStream(response, {
    onContent(chunk) {
      content.push(chunk)
      abortController.abort()
    },
    onDone() {
      done += 1
    },
  }, abortController.signal)

  assert.deepEqual(content, ['first'])
  assert.equal(done, 0)
  assert.equal(cancelled, true)
  assert.doesNotThrow(() => response.body.getReader().releaseLock())
})

test('absorbs a rejecting cancel promise when aborted', async () => {
  const abortController = new AbortController()
  const response = {
    body: new ReadableStream({
      start(streamController) {
        streamController.enqueue(encoder.encode('data: {"content":"first"}\n\n'))
      },
      pull() {},
      cancel() {
        return Promise.reject(new Error('cancel failed'))
      },
    }),
  }

  await assert.doesNotReject(consumeChatStream(response, {
    onContent() {
      abortController.abort()
    },
  }, abortController.signal))
})

test('cancels an open source after DONE', async () => {
  let cancelled = false
  const response = {
    body: new ReadableStream({
      start(streamController) {
        streamController.enqueue(encoder.encode('data: [DONE]\n\n'))
      },
      pull() {},
      cancel() {
        cancelled = true
      },
    }),
  }

  await consumeChatStream(response)

  assert.equal(cancelled, true)
})

test('cancels an open source after malformed data or a handler error', async (t) => {
  await t.test('malformed data', async () => {
    let cancelled = false
    const response = {
      body: new ReadableStream({
        start(streamController) {
          streamController.enqueue(encoder.encode('data: not-json\n\n'))
        },
        pull() {},
        cancel() {
          cancelled = true
        },
      }),
    }

    await assert.rejects(consumeChatStream(response), /Malformed chat stream payload/)
    assert.equal(cancelled, true)
  })

  await t.test('handler error', async () => {
    let cancelled = false
    const response = {
      body: new ReadableStream({
        start(streamController) {
          streamController.enqueue(encoder.encode('data: {"content":"first"}\n\n'))
        },
        pull() {},
        cancel() {
          cancelled = true
        },
      }),
    }

    await assert.rejects(
      consumeChatStream(response, {
        onContent() {
          throw new Error('handler failed')
        },
      }),
      /handler failed/,
    )
    assert.equal(cancelled, true)
  })
})

test('stopping an old request cannot change a newer assistant response', () => {
  setActivePinia(createPinia())
  const chat = useChatStore()

  chat.addUserMessage('first')
  const firstAssistant = chat.addAssistantMessage('')
  chat.appendToAssistant(firstAssistant, 'partial')
  chat.stopAssistantMessage(firstAssistant)

  chat.addUserMessage('second')
  const secondAssistant = chat.addAssistantMessage('')
  chat.failAssistantMessage(firstAssistant)

  assert.equal(firstAssistant.content, 'partial')
  assert.equal(firstAssistant.status, 'stopped')
  assert.equal(secondAssistant.status, 'streaming')
})

test('a completed or failed response cannot be stopped afterwards', () => {
  setActivePinia(createPinia())
  const chat = useChatStore()

  const completed = chat.addAssistantMessage('done')
  chat.completeAssistantMessage(completed)
  chat.stopAssistantMessage(completed)

  const failed = chat.addAssistantMessage('partial')
  chat.failAssistantMessage(failed)
  chat.stopAssistantMessage(failed)

  assert.equal(completed.status, 'completed')
  assert.equal(failed.status, 'error')
})
