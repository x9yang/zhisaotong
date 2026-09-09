import assert from 'node:assert/strict'
import test from 'node:test'

import { runChatRequest } from '../src/services/chat_request.js'

const encoder = new TextEncoder()

function streamResponse(records) {
  return {
    ok: true,
    status: 200,
    body: new ReadableStream({
      start(controller) {
        for (const record of records) controller.enqueue(encoder.encode(record))
        controller.close()
      },
    }),
  }
}

test('keeps HTTP and SSE error details in the assistant content', async () => {
  const events = []
  const callbacks = {
    onContent: (content) => events.push(['content', content]),
    onComplete: () => events.push(['complete']),
    onStop: () => events.push(['stop']),
    onFail: () => events.push(['fail']),
  }

  await runChatRequest({
    fetchImpl: async () => ({ ok: false, status: 500, text: async () => '{"detail":"gateway detail"}' }),
    message: 'hello',
    imageBase64: '',
    threadId: 'thread-1',
    token: 'token',
    ...callbacks,
  })

  await runChatRequest({
    fetchImpl: async () => streamResponse(['data: {"content":"partial"}\n\ndata: {"error":"agent detail"}\n\ndata: [DONE]\n\n']),
    message: 'hello',
    imageBase64: '',
    threadId: 'thread-1',
    token: 'token',
    ...callbacks,
  })

  assert.deepEqual(events, [
    ['content', '\ngateway detail'],
    ['fail'],
    ['content', 'partial'],
    ['content', '\n错误: agent detail'],
    ['fail'],
  ])
})

test('logs out and redirects on 401 while preserving the request payload', async () => {
  let request
  let loggedOut = 0
  const routes = []
  const contents = []

  await runChatRequest({
    fetchImpl: async (_url, init) => {
      request = init
      return { ok: false, status: 401, text: async () => '{"detail":"expired"}' }
    },
    auth: { logout: () => { loggedOut += 1 } },
    router: { push: async (route) => { routes.push(route) } },
    token: 'token',
    message: 'with image',
    imageBase64: 'abc123',
    threadId: 'thread-2',
    onContent: (content) => contents.push(content),
    onComplete: () => assert.fail('must not complete'),
    onStop: () => assert.fail('must not stop'),
    onFail: () => {},
  })

  assert.equal(loggedOut, 1)
  assert.deepEqual(routes, ['/login'])
  assert.equal(request.headers.Authorization, 'Bearer token')
  assert.deepEqual(JSON.parse(request.body), {
    message: 'with image',
    image_base64: 'abc123',
    thread_id: 'thread-2',
  })
  assert.deepEqual(contents, ['\nexpired'])
})

test('an aborted old request does not report an error while a newer request completes', async () => {
  const firstController = new AbortController()
  const firstEvents = []
  const secondEvents = []
  let releaseFirst
  const firstResponse = {
    ok: true,
    status: 200,
    body: new ReadableStream({
      pull() {
        return new Promise((resolve) => { releaseFirst = resolve })
      },
    }),
  }

  const first = runChatRequest({
    fetchImpl: async () => firstResponse,
    signal: firstController.signal,
    onContent: (content) => firstEvents.push(content),
    onComplete: () => firstEvents.push('complete'),
    onStop: () => firstEvents.push('stopped'),
    onFail: () => firstEvents.push('failed'),
  })

  firstController.abort()
  const second = runChatRequest({
    fetchImpl: async () => streamResponse(['data: {"content":"new"}\n\ndata: [DONE]\n\n']),
    onContent: (content) => secondEvents.push(content),
    onComplete: () => secondEvents.push('complete'),
    onStop: () => secondEvents.push('stopped'),
    onFail: () => secondEvents.push('failed'),
  })
  releaseFirst?.()

  await Promise.all([first, second])

  assert.deepEqual(firstEvents, ['stopped'])
  assert.deepEqual(secondEvents, ['new', 'complete'])
})
