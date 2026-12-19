import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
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
  active: Conversation | null
  messages: ChatMessage[]
}

export interface SavedChatDependencies {
  conversations: Pick<typeof conversationsApi, 'get' | 'list'>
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

function blankChat(conversations: Conversation[]): InitialSavedChatState {
  return { conversations, active: null, messages: [] }
}

export async function loadInitialSavedChat(
  routeConversationId?: string,
  dependencies: SavedChatDependencies = SAVED_CHAT_DEPENDENCIES,
): Promise<InitialSavedChatState> {
  let conversations = await dependencies.conversations.list()
  if (!routeConversationId) return blankChat(conversations)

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
    const active = conversations[0]
    if (!active) return blankChat(conversations)
    const messages = await loadSavedHistory(active.id, dependencies.messages)
    return { conversations, active, messages }
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'DevSafar could not finish that request. Please try again.'
}

const RUN_DEPENDENCIES = { conversationsApi, messagesApi, readTripEventStream, pollTripResult }

interface ChatRun {
  isSending: boolean
  progress: PlanningProgress
  error?: unknown
  userMessage?: ChatMessage
  inlineMessages?: ChatMessage[]
  history?: ChatMessage[]
  conversation?: Conversation
}

export function createSavedChatRuns(api = RUN_DEPENDENCIES) {
  const controllers = new Map<string, AbortController>()
  const listeners = new Set<() => void>()
  let snapshot = new Map<string, ChatRun>()

  function publish(next: Map<string, ChatRun>) {
    snapshot = next
    listeners.forEach((listener) => listener())
  }

  async function send(conversationId: string | null, draftKey: string, content: string, onCreated?: (id: string) => void) {
    let key = conversationId ?? draftKey
    if (controllers.has(key)) return
    const controller = new AbortController()
    controllers.set(key, controller)
    let run: ChatRun = { ...snapshot.get(key), isSending: true, progress: INITIAL_PLANNING_PROGRESS, error: undefined }
    function update(patch: Partial<ChatRun>) {
      if (controller.signal.aborted) return
      run = { ...run, ...patch }
      publish(new Map(snapshot).set(key, run))
    }
    update({})

    try {
      if (!conversationId) {
        const created = await api.conversationsApi.create()
        if (controller.signal.aborted) return
        controllers.delete(key)
        controllers.set(created.id, controller)
        const next = new Map(snapshot)
        next.delete(key)
        key = conversationId = created.id
        run = { ...run, conversation: created }
        publish(next.set(key, run))
        onCreated?.(key)
      }
      const started = await api.messagesApi.postAsync(conversationId, content)
      if (controller.signal.aborted) return
      if ('assistant_message' in started) {
        update({
          inlineMessages: [
            ...(run.inlineMessages ?? []),
            ...(run.userMessage ? [run.userMessage] : []),
            started.user_message,
            started.assistant_message,
          ],
          userMessage: undefined,
        })
        return
      }
      update({ userMessage: started.user_message })
      const terminal = await api.readTripEventStream({
        eventsUrl: started.events_url,
        signal: controller.signal,
        onEvent: (event) => {
          if (event.event === 'progress') {
            update({ progress: { ...run.progress, [event.stage]: event.status } })
          }
        },
      })
      if (terminal?.event === 'failed') throw new Error(terminal.message)
      if (!terminal) await api.pollTripResult(started.trip_id, controller.signal)
      if (controller.signal.aborted) return

      const [history, updated] = await Promise.all([
        loadSavedHistory(conversationId, api.messagesApi),
        api.conversationsApi.get(conversationId).catch(() => null),
      ])
      if (!terminal) {
        const userIndex = history.findIndex((message) => message.id === started.user_message.id)
        if (userIndex === -1 || !history.slice(userIndex + 1).some((message) => message.role === 'assistant')) {
          throw new Error('The reply did not finish. Please try again.')
        }
      }
      update({ history, inlineMessages: undefined, conversation: updated ?? run.conversation })
    } catch (caught) {
      update({ error: caught })
    } finally {
      if (controllers.get(key) === controller) controllers.delete(key)
      update({ isSending: false })
    }
  }

  function remove(key: string) {
    controllers.get(key)?.abort()
    controllers.delete(key)
    const next = new Map(snapshot)
    next.delete(key)
    publish(next)
  }

  function clear() {
    controllers.forEach((controller) => controller.abort())
    controllers.clear()
    publish(new Map())
  }

  return {
    send, remove, clear,
    getSnapshot: () => snapshot,
    subscribe: (listener: () => void) => {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
  }
}

export function useSavedChat(routeConversationId: string | undefined, userId: string | undefined, draftKey: string) {
  const { owner, runs, deletedIds } = useMemo(() => ({
    owner: userId, runs: createSavedChatRuns(), deletedIds: new Set<string>(),
  }), [userId])
  const runStates = useSyncExternalStore(runs.subscribe, runs.getSnapshot)
  const key = `${owner}:${routeConversationId ?? draftKey}`
  const initialLoad = useRef<{ key: string; promise: Promise<InitialSavedChatState> } | null>(null)
  const [view, setView] = useState<{ key: string; loaded?: InitialSavedChatState; error?: unknown }>()
  const [sidebar, setSidebar] = useState<{ owner: string; conversations: Conversation[] }>()
  const [actionError, setActionError] = useState<{ key: string; caught: unknown }>()

  useEffect(() => {
    if (!userId) return
    if (initialLoad.current?.key !== key) initialLoad.current = { key, promise: loadInitialSavedChat(routeConversationId) }
    const load = initialLoad.current
    let current = true
    load.promise.then((loaded) => {
      if (!current || initialLoad.current !== load) return
      setSidebar({ owner: userId, conversations: loaded.conversations.filter((item) => !deletedIds.has(item.id)) })
      setView({ key, loaded })
    }).catch((caught: unknown) => {
      if (current && initialLoad.current === load) setView({ key, error: caught })
    })
    return () => { current = false }
  }, [deletedIds, key, routeConversationId, userId])

  useEffect(() => () => runs.clear(), [runs])

  const currentView = view?.key === key ? view : undefined
  const selected = currentView?.loaded?.active ?? null
  const run = runStates.get(selected?.id ?? routeConversationId ?? draftKey)
  const activeConversation = run?.conversation ?? selected
  const isLoading = Boolean(userId && !currentView)
  // A history read started during navigation can finish before the background reply is saved.
  const loadedMessages = currentView?.loaded?.messages ?? []
  const history = run?.history && run.history.length >= loadedMessages.length ? run.history : loadedMessages
  const unsyncedMessages = [...(run?.inlineMessages ?? []), ...(run?.userMessage ? [run.userMessage] : [])]
  const historyIds = new Set(history.map((item) => item.id))
  const messages = unsyncedMessages.length > 0
    ? [...history, ...unsyncedMessages.filter((item) => !historyIds.has(item.id))] : history
  const baseConversations = sidebar && sidebar.owner === userId ? sidebar.conversations : []
  const knownIds = new Set(baseConversations.map((item) => item.id))
  const conversations = [
    ...Array.from(runStates.values()).reverse().flatMap(({ conversation }) =>
      conversation && !knownIds.has(conversation.id) ? [conversation] : []),
    ...baseConversations.map((item) => runStates.get(item.id)?.conversation ?? item),
  ]
  const failure = (actionError?.key === key ? actionError.caught : undefined) ?? run?.error ?? currentView?.error

  async function deleteConversation(conversationId: string) {
    setActionError(undefined)
    try {
      await conversationsApi.delete(conversationId)
      deletedIds.add(conversationId)
      runs.remove(conversationId)
      setSidebar((current) => current && { ...current, conversations: current.conversations.filter((item) => item.id !== conversationId) })
      if (activeConversation?.id === conversationId) {
        return conversations.find((item) => item.id !== conversationId)?.id ?? null
      }
    } catch (caught) {
      setActionError({ key, caught })
    }
  }

  async function clearAllConversations() {
    setActionError(undefined)
    try {
      await conversationsApi.clearAll()
      initialLoad.current = null
      runs.clear()
      setSidebar(undefined)
    } catch (caught) {
      setActionError({ key, caught })
      throw caught
    }
  }

  function send(content: string, openConversation: (id: string) => void) {
    if (!userId || isLoading) return
    setActionError(undefined)
    if (activeConversation && activeConversation.id !== routeConversationId) {
      openConversation(activeConversation.id)
    }
    return runs.send(activeConversation?.id ?? null, draftKey, content, openConversation)
  }

  return {
    conversations, activeConversation, messages, isLoading,
    progress: run?.progress ?? INITIAL_PLANNING_PROGRESS,
    isSending: run?.isSending ?? false,
    error: failure === undefined ? null : errorMessage(failure),
    needsSignIn: !userId || (failure instanceof ApiError && failure.status === 401),
    deleteConversation, clearAllConversations, send,
  }
}
