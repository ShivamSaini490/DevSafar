import type { AsyncPlanningResponse, ChatMessage, MessageTurnResponse } from '../types/conversation.ts'
import { apiRequest } from './apiClient.ts'

export const messagesApi = {
  list: (conversationId: string, limit = 50, offset = 0) =>
    apiRequest<ChatMessage[]>(
      `/api/v1/conversations/${conversationId}/messages?limit=${limit}&offset=${offset}`,
    ),
  postAsync: (conversationId: string, content: string) =>
    apiRequest<AsyncPlanningResponse | MessageTurnResponse>(
      `/api/v1/conversations/${conversationId}/messages?async=true&inline_replies=true`,
      { method: 'POST', body: { content } },
    ),
  postSync: (conversationId: string, content: string) =>
    apiRequest<MessageTurnResponse>(`/api/v1/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: { content },
    }),
}
