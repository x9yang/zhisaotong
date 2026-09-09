function streamError(message, cause) {
  return new Error(message, cause === undefined ? undefined : { cause })
}

function dataFromRecord(record) {
  return record
    .split(/\r?\n/)
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n')
}

export async function consumeChatStream(response, handlers = {}, signal) {
  if (!response?.body?.getReader) {
    throw streamError('Chat stream response is missing a readable body')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let aborted = signal?.aborted === true
  let cancellationPromise

  const cancelReader = () => {
    if (!cancellationPromise) {
      try {
        cancellationPromise = Promise.resolve(reader.cancel()).catch(() => {})
      } catch {
        cancellationPromise = Promise.resolve()
      }
    }
    return cancellationPromise
  }

  const abortReader = () => {
    aborted = true
    void cancelReader()
  }

  signal?.addEventListener('abort', abortReader, { once: true })

  try {
    while (!aborted) {
      const { value, done } = await reader.read()
      if (aborted) return

      if (value) buffer += decoder.decode(value, { stream: !done })

      let separatorIndex
      while (!aborted && (separatorIndex = buffer.search(/\r?\n\r?\n/)) !== -1) {
        const record = buffer.slice(0, separatorIndex)
        buffer = buffer.slice(separatorIndex).replace(/^\r?\n\r?\n/, '')
        const data = dataFromRecord(record)

        if (!data) continue
        if (data === '[DONE]') {
          handlers.onDone?.()
          return
        }

        let payload
        try {
          payload = JSON.parse(data)
        } catch (error) {
          throw streamError('Malformed chat stream payload', error)
        }

        if (!payload || typeof payload !== 'object') {
          throw streamError('Malformed chat stream payload')
        }

        if (Object.hasOwn(payload, 'error')) handlers.onError?.(payload.error)
        if (Object.hasOwn(payload, 'content')) handlers.onContent?.(payload.content)
      }

      if (done) {
        throw streamError('Chat stream ended before [DONE]')
      }
    }
  } finally {
    signal?.removeEventListener('abort', abortReader)
    await cancelReader()
    reader.releaseLock()
  }
}
