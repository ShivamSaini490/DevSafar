import { ArrowLeft } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Logo } from '../../../components/common/Logo.tsx'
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
  const { user, isCheckingSession, logout } = useAuth()
  const {
    conversations,
    activeConversation,
    messages,
    progress,
    isLoading: isLoadingChat,
    isSending,
    error,
    needsSignIn,
    startNewChat,
    deleteConversation,
    clearAllConversations,
    send,
  } = useSavedChat(routeConversationId, user?.id)
  const [draft, setDraft] = useState('')
  const [showProfile, setShowProfile] = useState(false)
  const [isClearing, setIsClearing] = useState(false)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const isEmpty = messages.length === 0 && !error && !isSending
  const isLoading = isCheckingSession || isLoadingChat

  function newChat() {
    setDraft('')
    startNewChat()
    if (routeConversationId) navigate('/chat')
  }

  async function submitMessage(text: string) {
    const conversationId = await send(text)
    if (conversationId && conversationId !== routeConversationId) {
      navigate(`/chat/${conversationId}`, { replace: true })
    }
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
      setDraft('')
      navigate('/chat', { replace: true })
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

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto grid w-full max-w-7xl items-start gap-6 px-4 py-6 lg:grid-cols-[18rem_minmax(0,1fr)] lg:px-8">
          <SavedChatSidebar
            conversations={conversations}
            activeConversationId={activeConversation?.id ?? null}
            onCreate={newChat}
            onDelete={(conversationId) => void deleteConversation(conversationId)}
            onSelect={(conversationId) => {
              setDraft('')
              navigate(`/chat/${conversationId}`)
            }}
          />
          <section className={`flex min-w-0 flex-col rounded-3xl bg-white px-1 sm:px-4 ${isEmpty ? 'min-h-[32rem] justify-center' : ''}`}>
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
                  loadingIndicator={<PlanningStageProgress progress={progress} />}
                  error={error}
                  onFillFollowup={fillComposer}
                />
              )}
            </div>
          </section>
        </div>
      </main>

      <div className="shrink-0 border-t border-line bg-white">
        <div className="mx-auto grid w-full max-w-7xl gap-6 px-4 py-4 lg:grid-cols-[18rem_minmax(0,1fr)] lg:px-8">
          <div className="hidden lg:block" aria-hidden="true" />
          <div className="mx-auto w-full max-w-4xl">
            <ChatInput
              value={draft}
              onChange={setDraft}
              onSubmit={(text) => void submitMessage(text)}
              disabled={isLoading || isSending || !user || needsSignIn}
              inputRef={inputRef}
            />
          </div>
        </div>
      </div>
    </div>
  )
}
