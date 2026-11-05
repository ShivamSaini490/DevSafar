import { ArrowLeft } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Logo } from '../../../components/common/Logo.tsx'
import { ChatInput } from '../components/ChatInput.tsx'
import { ChatMessages } from '../components/ChatMessages.tsx'
import { ChatWelcome } from '../components/ChatWelcome.tsx'
import { useSavedChat } from '../useSavedChat.ts'
import { PlanningStageProgress } from './PlanningStageProgress.tsx'
import { SavedChatSidebar } from './SavedChatSidebar.tsx'

export function SavedChatPage({ routeConversationId }: { routeConversationId?: string }) {
  const navigate = useNavigate()
  const {
    conversations,
    activeConversation,
    messages,
    progress,
    isLoading,
    isSending,
    error,
    needsSignIn,
    createConversation,
    deleteConversation,
    send,
  } = useSavedChat(routeConversationId)
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const isEmpty = messages.length === 0 && !error

  function fillComposer(prompt: string) {
    setDraft(prompt)
    inputRef.current?.focus()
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
        </nav>
      </header>

      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <div className="mx-auto mt-6 grid w-full max-w-6xl flex-1 gap-6 lg:grid-cols-2 lg:items-stretch">
          <SavedChatSidebar
            conversations={conversations}
            activeConversationId={activeConversation?.id ?? null}
            onCreate={() => void createConversation()}
            onDelete={(conversationId) => void deleteConversation(conversationId)}
            onSelect={(conversationId) => navigate(`/chat/${conversationId}`)}
          />
          <div className="flex flex-col justify-center rounded-3xl bg-white p-6 sm:p-12">
            {needsSignIn && (
              <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-800">
                Sign in to open saved chats. <Link to="/login" className="font-medium text-teal hover:underline">Sign in</Link>
              </p>
            )}
            {isLoading ? (
              <p className="mt-2 text-lg text-muted">Loading saved chats…</p>
            ) : isEmpty ? (
              <ChatWelcome onPick={fillComposer} />
            ) : (
              <>
                {isSending && <PlanningStageProgress progress={progress} />}
                <ChatMessages messages={messages} isSending={isSending} error={error} onFillFollowup={fillComposer} />
              </>
            )}
          </div>
        </div>
      </main>

      <div className="shrink-0 border-t border-line">
        <div className="mx-auto w-full max-w-3xl p-4">
          <ChatInput
            value={draft}
            onChange={setDraft}
            onSubmit={(text) => void send(text)}
            disabled={isLoading || isSending || !activeConversation}
            inputRef={inputRef}
          />
        </div>
      </div>
    </div>
  )
}
