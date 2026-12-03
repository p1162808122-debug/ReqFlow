import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { TaskStatus, TaskStatusResponse } from '@/types'

export const useTaskStore = defineStore('task', () => {
  const taskId = ref<string | null>(null)
  const taskStatus = ref<TaskStatus | null>(null)
  const statusData = ref<TaskStatusResponse | null>(null)
  const draftUserInput = ref('')
  const selectedProviderId = ref<string | null>(null)

  function setTaskId(id: string) {
    if (taskId.value !== id) {
      statusData.value = null
      taskStatus.value = null
    }
    taskId.value = id
  }

  function setTaskStatus(status: TaskStatus) {
    taskStatus.value = status
  }

  function setStatusData(data: TaskStatusResponse) {
    statusData.value = data
    taskStatus.value = data.status
  }

  function setSelectedProviderId(id: string | null) {
    selectedProviderId.value = id
  }

  return {
    taskId,
    taskStatus,
    statusData,
    draftUserInput,
    selectedProviderId,
    setTaskId,
    setTaskStatus,
    setStatusData,
    setSelectedProviderId,
  }
})
