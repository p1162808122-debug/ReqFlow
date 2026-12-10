import axios from 'axios'
import type {
  CreateTaskResponse,
  TaskStatusResponse,
  FeedbackRequest,
  FeedbackResponse,
  TaskResult,
  TaskListItem,
  TaskStats,
  ProviderProfile,
  ProviderPayload,
  ProviderTestResponse,
  ProviderModelsPayload,
  ProviderModelsResponse,
  ChatMessage,
} from '@/types'

const api = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

export function useTaskApi() {
  async function createTask(
    userInput: string,
    providerProfileId?: string | null
  ): Promise<CreateTaskResponse> {
    const { data } = await api.post<CreateTaskResponse>('/tasks', {
      user_input: userInput,
      provider_profile_id: providerProfileId,
    })
    return data
  }

  async function listProviders(): Promise<ProviderProfile[]> {
    const { data } = await api.get<ProviderProfile[]>('/providers')
    return data
  }

  async function testProvider(payload: ProviderPayload): Promise<ProviderTestResponse> {
    const { data } = await api.post<ProviderTestResponse>('/providers/test', payload)
    return data
  }

  async function fetchProviderModels(payload: ProviderModelsPayload): Promise<ProviderModelsResponse> {
    const { data } = await api.post<ProviderModelsResponse>('/providers/models', payload)
    return data
  }

  async function createProvider(payload: ProviderPayload): Promise<ProviderProfile> {
    const { data } = await api.post<ProviderProfile>('/providers', payload)
    return data
  }

  async function deleteProvider(profileId: string): Promise<{ profile_id: string; deleted: boolean }> {
    const { data } = await api.delete<{ profile_id: string; deleted: boolean }>(`/providers/${profileId}`)
    return data
  }

  async function listMessages(taskId: string): Promise<ChatMessage[]> {
    const { data } = await api.get<ChatMessage[]>(`/tasks/${taskId}/messages`)
    return data
  }

  async function chat(taskId: string, content: string): Promise<ChatMessage> {
    const { data } = await api.post<ChatMessage>(`/tasks/${taskId}/chat`, { content })
    return data
  }

  async function steer(taskId: string, content: string, targetNode = 'engineer') {
    const { data } = await api.post(`/tasks/${taskId}/steer`, {
      content,
      target_node: targetNode,
    })
    return data
  }

  async function control(taskId: string, action: 'pause' | 'resume' | 'cancel') {
    const { data } = await api.post(`/tasks/${taskId}/${action}`)
    return data
  }

  async function getTaskStatus(taskId: string): Promise<TaskStatusResponse> {
    const { data } = await api.get<TaskStatusResponse>(`/tasks/${taskId}`)
    return data
  }

  async function submitFeedback(
    taskId: string,
    payload: FeedbackRequest
  ): Promise<FeedbackResponse> {
    const { data } = await api.post<FeedbackResponse>(
      `/tasks/${taskId}/feedback`,
      payload
    )
    return data
  }

  async function getTaskResult(taskId: string): Promise<TaskResult> {
    const { data } = await api.get<TaskResult>(`/tasks/${taskId}/result`)
    return data
  }
  async function generateManual(taskId: string): Promise<TaskResult> {
    const { data } = await api.post(`/tasks/${taskId}/manual`)
    return data as TaskResult
  }

  async function listTasks(limit = 50, offset = 0): Promise<TaskListItem[]> {
    const { data } = await api.get<TaskListItem[]>('/tasks', {
      params: { limit, offset },
    })
    return data
  }
  async function getTaskStats(): Promise<TaskStats> {
    const { data } = await api.get<TaskStats>('/tasks/stats')
    return data
  }
  async function deleteTask(taskId: string): Promise<{
    checkpoint_deleted: boolean
    outputs_deleted: boolean
    memories_deleted: boolean
  }> {
    const { data } = await api.delete(`/tasks/${taskId}`)
    return data
  }

  return {
    createTask,
    getTaskStatus,
    submitFeedback,
    getTaskResult,
    generateManual,
    listTasks,
    getTaskStats,
    deleteTask,
    listProviders,
    testProvider,
    fetchProviderModels,
    createProvider,
    deleteProvider,
    listMessages,
    chat,
    steer,
    control,
  }
}
