import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient.ts'
import { conversationsApi } from '../../services/conversationsApi.ts'
import { messagesApi } from '../../services/messagesApi.ts'
import { pollTripResult, readTripEventStream } from '../../services/tripStream.ts'
import type { ChatMessage, Conversation } from '../../types/conversation.ts'
import {
  INITIAL_PLANNING_PROGRESS,
  type PlanningProgress,
} from '../../types/chat.ts'
import type { TripResponse } from '../../types/trip.ts'

export interface InitialSavedChatState {
  conversations: Conversation[]
  active: Conversation
  messages: ChatMessage[]
}

export interface SavedChatDependencies {
  conversations: Pick<typeof conversationsApi, 'create' | 'get' | 'list'>
  messages: Pick<typeof messagesApi, 'list'>
}

const SAVED_CHAT_DEPENDENCIES: SavedChatDependencies = {
  conversations: conversationsApi,
  messages: messagesApi,
}

function isMissingConversation(error: unknown): boolean {
  return error instanceof ApiError
    && error.status === 404
    && error.code === 'conversation_not_found'
}

async function loadDefaultConversation(
  conversations: Conversation[],
  dependencies: SavedChatDependencies,
): Promise<InitialSavedChatState> {
  const active = conversations[0] ?? await dependencies.conversations.create()
  const normalized = conversations.some((conversation) => conversation.id === active.id)
    ? conversations
    : [active, ...conversations]
  const messages = await dependencies.messages.list(active.id)
  return { conversations: normalized, active, messages }
}

export async function loadInitialSavedChat(
  routeConversationId?: string,
  dependencies: SavedChatDependencies = SAVED_CHAT_DEPENDENCIES,
): Promise<InitialSavedChatState> {
  let conversations = await dependencies.conversations.list()
  if (!routeConversationId) return loadDefaultConversation(conversations, dependencies)

  try {
    const active = await dependencies.conversations.get(routeConversationId)
    if (!conversations.some((conversation) => conversation.id === active.id)) {
      conversations = [active, ...conversations]
    }
    const messages = await dependencies.messages.list(active.id)
    return { conversations, active, messages }
  } catch (error) {
    if (!isMissingConversation(error)) throw error
    // A saved/expired route can remain in browser history after login. Refresh the
    // owned list and open a valid conversation instead of trapping the user on 404.
    conversations = await dependencies.conversations.list()
    return loadDefaultConversation(conversations, dependencies)
  }
}

function attachTrip(messages: ChatMessage[], trip: TripResponse): ChatMessage[] {
  const lastAssistantIndex = messages.findLastIndex((message) => message.role === 'assistant')
  if (lastAssistantIndex === -1) {
    return [
      ...messages,
      {
        id: crypto.randomUUID(),
        conversation_id: '',
        role: 'assistant',
        content: trip.status === 'needs_clarification' ? 'I need a few more trip details.' : 'Your trip plan is ready.',
        language: trip.language ?? trip.requirements.language ?? 'en',
        created_at: new Date().toISOString(),
        trip,
      },
    ]
  }
  return messages.map((message, index) => index === lastAssistantIndex ? { ...message, trip } : message)
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'DevSafar could not finish that request. Please try again.'
}

export function useSavedChat(routeConversationId?: string) {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeConversation, setActiveConversation] = useState<Conversation | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [progress, setProgress] = useState<PlanningProgress>(INITIAL_PLANNING_PROGRESS)
  const [isLoading, setIsLoading] = useState(true)
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [needsSignIn, setNeedsSignIn] = useState(false)
  const activeRequest = useRef<AbortController | null>(null)
  const initialLoad = useRef<{ key: string; promise: Promise<InitialSavedChatState> } | null>(null)

  useEffect(() => {
    const key = routeConversationId ?? 'latest'
    if (initialLoad.current?.key !== key) initialLoad.current = { key, promise: loadInitialSavedChat(routeConversationId) }
    let current = true
    initialLoad.current.promise
      .then((loaded) => {
        if (!current) return
        setConversations(loaded.conversations)
        setActiveConversation(loaded.active)
        setMessages(loaded.messages)
      })
      .catch((caught: unknown) => {
        if (!current) return
        setNeedsSignIn(caught instanceof ApiError && caught.status === 401)
        setError(errorMessage(caught))
      })
      .finally(() => {
        if (current) setIsLoading(false)
      })
    return () => { current = false }
  }, [routeConversationId])

  useEffect(() => () => activeRequest.current?.abort(), [])

  const selectConversation = useCallback(async (conversationId: string) => {
    activeRequest.current?.abort()
    setIsLoading(true)
    setError(null)
    try {
      const [conversation, history] = await Promise.all([
        conversationsApi.get(conversationId),
        messagesApi.list(conversationId),
      ])
      setActiveConversation(conversation)
      setMessages(history)
      setProgress(INITIAL_PLANNING_PROGRESS)
    } catch (caught) {
      setNeedsSignIn(caught instanceof ApiError && caught.status === 401)
      setError(errorMessage(caught))
    } finally {
      setIsLoading(false)
    }
  }, [])

  const createConversation = useCallback(async () => {
    activeRequest.current?.abort()
    setIsLoading(true)
    setError(null)
    try {
      const conversation = await conversationsApi.create()
      setConversations((current) => [conversation, ...current])
      setActiveConversation(conversation)
      setMessages([])
      setProgress(INITIAL_PLANNING_PROGRESS)
    } catch (caught) {
      setNeedsSignIn(caught instanceof ApiError && caught.status === 401)
      setError(errorMessage(caught))
    } finally {
      setIsLoading(false)
    }
  }, [])

  const deleteConversation = useCallback(async (conversationId: string) => {
    setError(null)
    try {
      await conversationsApi.delete(conversationId)
      const remaining = conversations.filter((conversation) => conversation.id !== conversationId)
      setConversations(remaining)
      if (activeConversation?.id !== conversationId) return
      if (remaining[0]) {
        await selectConversation(remaining[0].id)
      } else {
        await createConversation()
      }
    } catch (caught) {
      setNeedsSignIn(caught instanceof ApiError && caught.status === 401)
      setError(errorMessage(caught))
    }
  }, [activeConversation, conversations, createConversation, selectConversation])

  const clearAllConversations = useCallback(async () => {
    activeRequest.current?.abort()
    setError(null)
    try {
      await conversationsApi.clearAll()
      setConversations([])
      setActiveConversation(null)
      setMessages([])
      setProgress(INITIAL_PLANNING_PROGRESS)
    } catch (caught) {
      setNeedsSignIn(caught instanceof ApiError && caught.status === 401)
      setError(errorMessage(caught))
      throw caught
    }
  }, [])

  const send = useCallback(async (content: string) => {
    if (!activeConversation || isSending) return
    const controller = new AbortController()
    activeRequest.current?.abort()
    activeRequest.current = controller
    setError(null)
    setNeedsSignIn(false)
    setIsSending(true)
    setProgress(INITIAL_PLANNING_PROGRESS)

    try {
      const started = await messagesApi.postAsync(activeConversation.id, content)
      setMessages((current) => [...current, started.user_message])
      const terminal = await readTripEventStream({
        eventsUrl: started.events_url,
        signal: controller.signal,
        onEvent: (event) => {
          if (event.event === 'progress') {
            setProgress((current) => ({ ...current, [event.stage]: event.status }))
          }
        },
      })
      if (terminal?.event === 'failed') throw new Error(terminal.message)

      const trip = terminal?.event === 'completed' && terminal.trip
        ? terminal.trip
        : await pollTripResult(started.trip_id, controller.signal)
      if (!trip) throw new Error('Trip planning ended before a result was available. Please start a new plan.')

      const history = await messagesApi.list(activeConversation.id)
      setMessages(attachTrip(history, trip))
    } catch (caught) {
      if (controller.signal.aborted) return
      setNeedsSignIn(caught instanceof ApiError && caught.status === 401)
      setError(errorMessage(caught))
    } finally {
      if (activeRequest.current === controller) activeRequest.current = null
      if (!controller.signal.aborted) setIsSending(false)
    }
  }, [activeConversation, isSending])

  return {
    conversations,
    activeConversation,
    messages,
    progress,
    isLoading,
    isSending,
    error,
    needsSignIn,
    selectConversation,
    createConversation,
    deleteConversation,
    clearAllConversations,
    send,
  }
}
