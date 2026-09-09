import { consumeChatStream } from './chat_stream.js'

async function responseError(response) {
  const errText = await response.text()
  let message = '请求失败'
  try {
    const error = JSON.parse(errText)
    message = typeof error.detail === 'string' ? error.detail : JSON.stringify(error.detail)
  } catch {}
  return new Error(message)
}

export async function runChatRequest({
  fetchImpl = fetch,
  auth,
  router,
  token,
  message,
  imageBase64,
  threadId,
  signal,
  onContent,
  onComplete,
  onStop,
  onFail,
}) {
  try {
    const response = await fetchImpl('/api/chat/stream', {
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        message,
        image_base64: imageBase64 || null,
        thread_id: threadId,
      }),
      signal,
    })

    if (response.status === 401) {
      auth?.logout()
      await router?.push('/login')
    }
    if (!response.ok) throw await responseError(response)

    let streamFailed = false
    await consumeChatStream(response, {
      onContent,
      onError(error) {
        streamFailed = true
        onContent?.(`\n错误: ${error}`)
        onFail?.()
      },
      onDone() {
        if (!streamFailed) onComplete?.()
      },
    }, signal)

    if (signal?.aborted) onStop?.()
  } catch (error) {
    if (signal?.aborted || error?.name === 'AbortError') {
      onStop?.()
    } else {
      onContent?.(`\n${error.message}`)
      onFail?.()
    }
  }
}
