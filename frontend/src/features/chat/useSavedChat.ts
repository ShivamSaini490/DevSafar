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

async function loadSavedHistory(
  conversationId: string,
  api: SavedChatDependencies['messages'] = messagesApi,
): Promise<ChatMessage[]> {
  const pageSize = 50
  const history: ChatMessage[] = []
  for (let offset = 0; ; offset += pageSize) {
    const page = await api.list(conversationId, pageSize, offset)
    history.push(...page)
    if (page.length < pageSize) return history
  }
}

async function loadDefaultConversation(
  conversations: Conversation[],
  dependencies: SavedChatDependencies,
): Promise<InitialSavedChatState> {
  const active = conversations[0] ?? await dependencies.conversations.create()
  const normalized = conversations.some((conversation) => conversation.id === active.id)
    ? conversations
    : [active, ...conversations]
  const messages = await loadSavedHistory(active.id, dependencies.messages)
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
    const messages = await loadSavedHistory(active.id, dependencies.messages)
    return { conversations, active, messages }
  } catch (error) {
    if (!isMissingConversation(error)) throw error
    // A saved/expired route can remain in browser history after login. Refresh the
    // owned list and open a valid conversation instead of trapping the user on 404.
    conversations = await dependencies.conversations.list()
    return loadDefaultConversation(conversations, dependencies)
  }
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
        loadSavedHistory(conversationId),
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

      if (!terminal) await pollTripResult(started.trip_id, controller.signal)

      const [history, updatedConversation] = await Promise.all([
        loadSavedHistory(activeConversation.id),
        conversationsApi.get(activeConversation.id).catch(() => null),
      ])
      if (controller.signal.aborted) return
      if (!terminal) {
        const userIndex = history.findIndex((message) => message.id === started.user_message.id)
        if (userIndex === -1 || !history.slice(userIndex + 1).some((message) => message.role === 'assistant')) {
          throw new Error('The reply did not finish. Please try again.')
        }
      }
      setMessages(history)
      if (updatedConversation) {
        setConversations((current) => current.map((item) => item.id === updatedConversation.id ? updatedConversation : item))
        setActiveConversation((current) => current?.id === updatedConversation.id ? updatedConversation : current)
      }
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
