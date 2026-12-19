import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient.ts'
import { conversationsApi } from '../../services/conversationsApi.ts'
import { messagesApi } from '../../services/messagesApi.ts'
import type { TripStreamEvent } from '../../services/tripStream.ts'
import type { AsyncPlanningResponse, ChatMessage, Conversation, MessageTurnResponse } from '../../types/conversation.ts'
import sampleTrip from '../../test-fixtures/trip.sample.json'
import { isTripResponse } from '../../utils/tripResult.ts'
import { createSavedChatRuns, loadInitialSavedChat, type SavedChatDependencies } from './useSavedChat.ts'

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

describe('saved chat runs', () => {
  function runFixture() {
    const events = new Map<string, {
      signal: AbortSignal
      onEvent: (event: TripStreamEvent) => void
      finish: (event: TripStreamEvent) => void
    }>()
    const userMessage = (id: string, content: string): ChatMessage => ({
      id: `${id}-user`, conversation_id: id, role: 'user', content,
      created_at: currentConversation.created_at, language: 'en',
    })
    const histories = new Map<string, ChatMessage[]>()
    const postAsync = vi.fn(async (id: string, content: string): Promise<AsyncPlanningResponse | MessageTurnResponse> => {
      const user_message = userMessage(id, content)
      histories.set(id, [user_message, { ...user_message, id: `${id}-reply`, role: 'assistant', content: `Reply to ${id}` }])
      return { user_message, trip_id: id, status: 'running' as const, events_url: id }
    })
    const list = vi.fn(async (id: string) => histories.get(id) ?? [])
    const pollTripResult = vi.fn()
    const runs = createSavedChatRuns({
      conversationsApi: {
        ...conversationsApi,
        create: vi.fn().mockResolvedValue({ ...currentConversation, id: 'new-chat' }),
        get: vi.fn(async (id: string) => ({ ...currentConversation, id })),
      },
      messagesApi: { ...messagesApi, postAsync, list },
      readTripEventStream: ({ eventsUrl, signal, onEvent }) => new Promise((finish) => {
        events.set(eventsUrl, { signal, onEvent, finish })
      }),
      pollTripResult,
    })
    return { runs, events, postAsync, list, pollTripResult, userMessage }
  }

  it('appends inline replies without opening a stream, polling or reloading history', async () => {
    const { runs, events, postAsync, list, pollTripResult, userMessage } = runFixture()
    if (!isTripResponse(sampleTrip)) throw new Error('Expected a valid trip fixture')
    const greeting = userMessage('chat', 'Hi')
    const reply: ChatMessage = { ...greeting, id: 'reply', role: 'assistant', content: 'Hi! Where would you like to go?' }
    postAsync.mockResolvedValueOnce({ user_message: greeting, assistant_message: reply, trip: sampleTrip })

    await runs.send('chat', 'unused', greeting.content)

    expect(runs.getSnapshot().get('chat')).toMatchObject({ isSending: false, inlineMessages: [greeting, reply] })
    expect(events.size).toBe(0)
    expect(list).not.toHaveBeenCalled()
    expect(pollTripResult).not.toHaveBeenCalled()
  })

  it('tracks progress and replies independently when the second chat finishes first', async () => {
    const { runs, events, postAsync } = runFixture()
    const first = runs.send('first', 'unused', 'First prompt')
    await vi.waitFor(() => expect(events.has('first')).toBe(true))
    const second = runs.send('second', 'unused', 'Second prompt')
    await runs.send('first', 'unused', 'Duplicate prompt')
    await vi.waitFor(() => expect(events.has('second')).toBe(true))
    expect(postAsync).toHaveBeenCalledTimes(2)

    events.get('first')?.onEvent({ event: 'progress', stage: 'research', status: 'started', ts: '' })
    expect(runs.getSnapshot().get('first')?.progress.research).toBe('started')
    expect(runs.getSnapshot().get('second')?.progress.research).toBe('pending')
    events.get('second')?.finish({ event: 'completed', trip_id: 'second' })
    await second

    expect(events.get('first')?.signal.aborted).toBe(false)
    expect(runs.getSnapshot().get('first')?.isSending).toBe(true)
    expect(runs.getSnapshot().get('second')?.history?.map((item) => item.content))
      .toEqual(['Second prompt', 'Reply to second'])
    events.get('first')?.finish({ event: 'completed', trip_id: 'first' })
    await first
    expect(runs.getSnapshot().get('first')?.history?.map((item) => item.content))
      .toEqual(['First prompt', 'Reply to first'])
  })

  it('moves a draft run to its saved chat and keeps its failure local', async () => {
    const { runs, events } = runFixture()
    const created = vi.fn()
    const draft = runs.send(null, 'draft:location', 'New trip prompt', created)
    const other = runs.send('other', 'unused', 'Other trip prompt')
    await vi.waitFor(() => expect(events.has('new-chat')).toBe(true))
    expect(created).toHaveBeenCalledWith('new-chat')
    expect(runs.getSnapshot().has('draft:location')).toBe(false)
    expect(runs.getSnapshot().get('new-chat')?.userMessage?.content).toBe('New trip prompt')
    events.get('new-chat')?.finish({ event: 'failed', code: 'test_failure', message: 'New trip failed' })
    await draft
    expect(runs.getSnapshot().get('new-chat')?.error).toEqual(new Error('New trip failed'))
    expect(runs.getSnapshot().get('other')).toMatchObject({ isSending: true, error: undefined })
    events.get('other')?.finish({ event: 'completed', trip_id: 'other' })
    await other
  })
})
