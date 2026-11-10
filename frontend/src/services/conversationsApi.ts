import type { Conversation } from '../types/conversation.ts'
import { apiRequest } from './apiClient.ts'

export const conversationsApi = {
  create: (title?: string) =>
    apiRequest<Conversation>('/api/v1/conversations', {
      method: 'POST',
      body: title === undefined ? {} : { title },
    }),
  list: (limit = 50, offset = 0) =>
    apiRequest<Conversation[]>(`/api/v1/conversations?limit=${limit}&offset=${offset}`),
  get: (conversationId: string) => apiRequest<Conversation>(`/api/v1/conversations/${conversationId}`),
  delete: (conversationId: string) =>
    apiRequest<void>(`/api/v1/conversations/${conversationId}`, { method: 'DELETE' }),
  clearAll: () => apiRequest<void>('/api/v1/conversations/clear-all', { method: 'POST' }),
}
