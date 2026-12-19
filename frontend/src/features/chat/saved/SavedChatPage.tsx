import { ArrowLeft } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Logo } from '../../../components/common/Logo.tsx'
import { ThemeToggle } from '../../../components/common/ThemeToggle.tsx'
import { useTheme } from '../../../hooks/useTheme.ts'
import { AccountMenu } from '../../account/AccountMenu.tsx'
import { ProfileDialog } from '../../account/ProfileDialog.tsx'
import { useAuth } from '../../../hooks/useAuth.ts'
import { ChatInput } from '../components/ChatInput.tsx'
import { ChatMessages } from '../components/ChatMessages.tsx'
import { ChatWelcome } from '../components/ChatWelcome.tsx'
import { useSavedChat } from '../useSavedChat.ts'
import { PlanningStageProgress } from './PlanningStageProgress.tsx'
import { SavedChatSidebar } from './SavedChatSidebar.tsx'

export function SavedChatPage({ routeConversationId }: { routeConversationId?: string }) {
  const navigate = useNavigate()
  const { key: locationKey } = useLocation()
  const { user, isCheckingSession, logout } = useAuth()
  const { theme, toggleTheme } = useTheme()
  const viewKey = `${user?.id ?? 'guest'}:${locationKey}`
  const {
    conversations,
    activeConversation,
    messages,
    progress,
    isLoading: isLoadingChat,
    isSending,
    error,
    needsSignIn,
    deleteConversation,
    clearAllConversations,
    send,
  } = useSavedChat(routeConversationId, user?.id, `draft:${locationKey}`)
  const [draft, setDraft] = useState('')
  const [showProfile, setShowProfile] = useState(false)
  const [isClearing, setIsClearing] = useState(false)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const currentLocation = useRef<string | null>(null)
  const isEmpty = messages.length === 0 && !error && !isSending
  const isLoading = isCheckingSession || isLoadingChat

  useLayoutEffect(() => {
    currentLocation.current = viewKey
    return () => { currentLocation.current = null }
  }, [viewKey])

  function openChat(conversationId?: string | null, replace = false) {
    currentLocation.current = null
    setDraft('')
    navigate(conversationId ? `/chat/${conversationId}` : '/chat', { replace })
  }

  function submitMessage(text: string) {
    void send(text, (conversationId) => {
      if (currentLocation.current === viewKey) openChat(conversationId, true)
    })
  }

  async function removeChat(conversationId: string) {
    const next = await deleteConversation(conversationId)
    if (next !== undefined && currentLocation.current === viewKey) openChat(next, true)
  }

  function fillComposer(prompt: string) {
    setDraft(prompt)
    inputRef.current?.focus()
  }

  async function clearAllChats() {
    if (!window.confirm('Clear all saved chats? This cannot be undone.')) return
    setIsClearing(true)
    try {
      await clearAllConversations()
      openChat(null, true)
    } catch {
      // The chat hook already exposes a user-facing error in the page.
    } finally {
      setIsClearing(false)
    }
  }

  return (
    <div className="flex h-svh flex-col bg-white text-ink-soft">
      <header className="flex h-16 shrink-0 items-center justify-between gap-4 border-b border-line px-4 sm:px-8">
        <Logo className="text-ink-soft" />
        <nav aria-label="Chat" className="flex items-center gap-1.5 text-sm font-semibold">
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
          <Link to="/" className="inline-flex h-10 items-center gap-1.5 rounded-xl px-3 text-muted hover:text-teal">
            <ArrowLeft className="size-4" aria-hidden="true" />
            Home
          </Link>
          {user && (
            <AccountMenu
              user={user}
              onProfile={() => setShowProfile(true)}
              onClearAll={() => void clearAllChats()}
              onLogout={() => logout.mutate(undefined, { onSettled: () => navigate('/', { replace: true }) })}
              isClearing={isClearing}
              isLoggingOut={logout.isPending}
            />
          )}
        </nav>
      </header>

      {showProfile && <ProfileDialog onClose={() => setShowProfile(false)} />}

      {/* The sidebar stays fixed and scrolls its own list; only the chat column scrolls the answers. */}
      <main className="min-h-0 flex-1">
        <div className="mx-auto grid h-full w-full max-w-7xl grid-rows-[auto_minmax(0,1fr)] gap-4 px-4 pt-4 lg:grid-cols-[18rem_minmax(0,1fr)] lg:grid-rows-1 lg:gap-6 lg:px-8 lg:py-6">
          <SavedChatSidebar
            conversations={conversations}
            activeConversationId={activeConversation?.id ?? null}
            onCreate={() => openChat()}
            onDelete={(conversationId) => void removeChat(conversationId)}
            onSelect={(conversationId) => { if (conversationId !== routeConversationId) openChat(conversationId) }}
          />
          <div className="chat-scroll min-h-0 overflow-y-auto pb-6 lg:-my-6 lg:py-6">
          <section className={`flex min-w-0 flex-col rounded-3xl bg-white px-1 sm:px-4 ${isEmpty ? 'min-h-full justify-center' : ''}`}>
            <div className="mx-auto w-full max-w-4xl">
              {needsSignIn && !isCheckingSession && (
                <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-800">
                  Sign in to open saved chats. <Link to="/login" className="font-medium text-teal hover:underline">Sign in</Link>
                </p>
              )}
              {isLoading ? (
                <p className="mt-2 text-lg text-muted">Loading saved chats…</p>
              ) : isEmpty ? (
                <ChatWelcome onPick={fillComposer} />
              ) : (
                <ChatMessages
                  messages={messages}
                  isSending={isSending}
                  loadingIndicator={progress.research !== 'pending' ? <PlanningStageProgress progress={progress} /> : undefined}
                  error={error}
                  onFillFollowup={fillComposer}
                />
              )}
            </div>
          </section>
          </div>
        </div>
      </main>

      <div className="shrink-0 border-t border-line bg-white">
        <div className="mx-auto grid w-full max-w-7xl gap-6 px-4 py-4 lg:grid-cols-[18rem_minmax(0,1fr)] lg:px-8">
          <div className="hidden lg:block" aria-hidden="true" />
          <div className="mx-auto w-full max-w-4xl">
            <ChatInput
              value={draft}
              onChange={setDraft}
              onSubmit={submitMessage}
              disabled={isLoading || isSending || isClearing || !user || needsSignIn}
              inputRef={inputRef}
            />
          </div>
        </div>
      </div>
    </div>
  )
}
