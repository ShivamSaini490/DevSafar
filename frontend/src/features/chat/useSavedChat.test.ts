import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient.ts'
import type { ChatMessage, Conversation } from '../../types/conversation.ts'
import sampleTrip from '../../test-fixtures/trip.sample.json'
import { isTripResponse } from '../../utils/tripResult.ts'
import { loadInitialSavedChat, type SavedChatDependencies } from './useSavedChat.ts'

const currentConversation: Conversation = {
  id: '11111111-1111-4111-8111-111111111111',
  owner_id: '22222222-2222-4222-8222-222222222222',
  title: 'Current trip',
  created_at: '2026-11-06T10:00:00Z',
  expires_at: '2026-11-13T10:00:00Z',
}

const history: ChatMessage[] = []

function dependencies(options: {
  conversations?: Conversation[]
  getError?: ApiError
} = {}): SavedChatDependencies {
  const conversations = options.conversations ?? [currentConversation]
  return {
    conversations: {
      list: vi.fn().mockResolvedValue(conversations),
      get: options.getError
        ? vi.fn().mockRejectedValue(options.getError)
        : vi.fn().mockResolvedValue(currentConversation),
    },
    messages: {
      list: vi.fn().mockResolvedValue(history),
    },
  }
}

describe('loadInitialSavedChat', () => {
  it('opens a fresh draft after login while keeping old chats in the sidebar', async () => {
    const api = dependencies()

    const result = await loadInitialSavedChat(undefined, api)

    expect(result).toEqual({ conversations: [currentConversation], active: null, messages: [] })
    expect(api.conversations.get).not.toHaveBeenCalled()
    expect(api.messages.list).not.toHaveBeenCalled()
  })

  it('falls back to an owned conversation when a route points to an expired chat', async () => {
    const api = dependencies({
      getError: new ApiError(404, 'conversation_not_found', 'Conversation not found.'),
    })

    const result = await loadInitialSavedChat('expired-conversation', api)

    expect(result.active).toEqual(currentConversation)
    expect(api.conversations.list).toHaveBeenCalledTimes(2)
    expect(api.messages.list).toHaveBeenCalledWith(currentConversation.id, 50, 0)
  })

  it('opens a blank draft when the stale route owner has no active chats', async () => {
    const api = dependencies({
      conversations: [],
      getError: new ApiError(404, 'conversation_not_found', 'Conversation not found.'),
    })

    const result = await loadInitialSavedChat('expired-conversation', api)

    expect(result).toEqual({ conversations: [], active: null, messages: [] })
    expect(api.messages.list).not.toHaveBeenCalled()
  })

  it('does not hide network, authentication, or unexpected API failures', async () => {
    const failure = new ApiError(503, 'service_unavailable', 'Service unavailable.')
    const api = dependencies({ getError: failure })

    await expect(loadInitialSavedChat('current-conversation', api)).rejects.toBe(failure)
  })

  it('loads saved trip cards on their own replies across history pages', async () => {
    const api = dependencies()
    if (!isTripResponse(sampleTrip)) throw new Error('Expected a valid trip fixture')
    const reply: ChatMessage = {
      id: 'last-reply', conversation_id: currentConversation.id, role: 'assistant',
      content: 'Your trip is ready.', language: 'en', created_at: currentConversation.created_at,
      trip: sampleTrip,
    }
    const firstPage = Array.from({ length: 50 }, (_, index): ChatMessage => ({
      ...reply, id: `earlier-${index}`, trip: undefined,
    }))
    vi.mocked(api.messages.list).mockResolvedValueOnce(firstPage).mockResolvedValueOnce([reply])

    const result = await loadInitialSavedChat(currentConversation.id, api)

    expect(result.messages.slice(0, 50)).toEqual(firstPage)
    expect(result.messages.at(-1)?.trip).toEqual(sampleTrip)
    expect(api.messages.list).toHaveBeenLastCalledWith(currentConversation.id, 50, 50)
  })
})
