import { ref, toValue, onUnmounted, type MaybeRefOrGetter } from 'vue'
import type { SSEEvent } from '@/types'

export function useSSE(taskId: MaybeRefOrGetter<string | null>) {
  const lastEvent = ref<SSEEvent | null>(null)
  const isConnected = ref(false)
  const error = ref<string | null>(null)
  let eventSource: EventSource | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let activeTaskId: string | null = null

  function clearReconnectTimer() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
  }

  function connect(overrideTaskId?: string | null) {
    const resolvedTaskId = overrideTaskId !== undefined ? overrideTaskId : toValue(taskId)
    if (!resolvedTaskId) return

    // Reuse an existing active or scheduled stream for the same task
    if (
      activeTaskId === resolvedTaskId &&
      (eventSource?.readyState === EventSource.CONNECTING ||
        eventSource?.readyState === EventSource.OPEN ||
        reconnectTimer !== null)
    ) {
      return
    }

    disconnect()
    activeTaskId = resolvedTaskId

    const url = `/api/tasks/${resolvedTaskId}/stream`
    const source = new EventSource(url)
    eventSource = source
    isConnected.value = true
    error.value = null

    source.onmessage = (e) => {
      if (eventSource !== source) return
      try {
        const parsed: SSEEvent = JSON.parse(e.data)
        lastEvent.value = parsed
        if (parsed.type === 'error') {
          error.value = parsed.message || 'Unknown error'
        }
        if (parsed.type === 'done' || parsed.type === 'error') {
          disconnect()
        }
      } catch {
        // ignore malformed events
      }
    }

    source.onerror = () => {
      if (eventSource !== source) return
      isConnected.value = false
      source.close()
      eventSource = null
      clearReconnectTimer()
      const targetId = activeTaskId
      // auto-reconnect after 3s unless disconnected before firing
      reconnectTimer = setTimeout(() => {
        reconnectTimer = null
        if (targetId && activeTaskId === targetId) {
          connect(targetId)
        }
      }, 3000)
    }
  }

  function disconnect() {
    clearReconnectTimer()
    activeTaskId = null
    if (eventSource) {
      eventSource.close()
      eventSource = null
    }
    isConnected.value = false
  }

  onUnmounted(() => disconnect())

  return { lastEvent, isConnected, error, connect, disconnect }
}
