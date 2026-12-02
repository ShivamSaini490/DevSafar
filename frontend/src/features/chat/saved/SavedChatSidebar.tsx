import { AnimatePresence, motion } from 'framer-motion'
import { MessageSquare, Plus, Trash2 } from 'lucide-react'
import { Button } from '../../../components/ui/Button.tsx'
import type { Conversation } from '../../../types/conversation.ts'

interface SavedChatSidebarProps {
  conversations: Conversation[]
  activeConversationId: string | null
  onCreate: () => void
  onDelete: (conversationId: string) => void
  onSelect: (conversationId: string) => void
}

function expiryLabel(expiresAt: string): string {
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium' }).format(new Date(expiresAt))
}

export function SavedChatSidebar({
  conversations,
  activeConversationId,
  onCreate,
  onDelete,
  onSelect,
}: SavedChatSidebarProps) {
  return (
    // On large screens the sidebar fills its column height; only the list below scrolls.
    <aside className="flex min-w-0 flex-col rounded-3xl bg-mint p-5 sm:p-6 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h2 className="font-display text-2xl font-bold tracking-tight text-ink-soft">Saved chats</h2>
        <p className="mt-1 text-sm text-muted">Your account chats expire after 7 days.</p>
        <Button type="button" className="mt-5 inline-flex w-full items-center justify-center gap-2" onClick={onCreate}>
          <Plus className="size-4" aria-hidden="true" />
          New chat
        </Button>
        {conversations.length > 0 && (
          <p className="eyebrow mt-5 !text-[11px] text-muted">
            {conversations.length} {conversations.length === 1 ? 'chat' : 'chats'}
          </p>
        )}
      </div>

      <ul className="sidebar-scroll -mx-1 mt-3 flex gap-2.5 overflow-x-auto px-1 pb-1 lg:min-h-0 lg:flex-1 lg:flex-col lg:overflow-x-visible lg:overflow-y-auto lg:pr-2">
        <AnimatePresence initial={false}>
          {conversations.map((conversation) => {
            const isActive = conversation.id === activeConversationId
            return (
              <motion.li
                key={conversation.id}
                layout
                initial={{ opacity: 0, y: -8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, x: -16, transition: { duration: 0.18 } }}
                transition={{ duration: 0.22, ease: 'easeOut' }}
                className={`group relative min-w-64 shrink-0 rounded-xl border text-sm transition-colors lg:min-w-0 ${
                  isActive
                    ? 'border-teal/40 bg-white shadow-sm ring-1 ring-teal/20'
                    : 'border-transparent bg-white/70 hover:border-line hover:bg-white'
                }`}
              >
                {isActive && (
                  <span className="absolute inset-y-3 left-0 w-1 rounded-r-full bg-teal" aria-hidden="true" />
                )}
                <button
                  type="button"
                  aria-current={isActive ? 'page' : undefined}
                  className="flex w-full items-start gap-2.5 rounded-xl px-4 py-3 pr-11 text-left"
                  onClick={() => onSelect(conversation.id)}
                >
                  <MessageSquare
                    className={`mt-0.5 size-4 shrink-0 ${isActive ? 'text-teal' : 'text-muted'}`}
                    aria-hidden="true"
                  />
                  <span className="min-w-0">
                    <span className={`block truncate font-medium ${isActive ? 'text-teal-deep' : 'text-ink-soft'}`}>
                      {conversation.title}
                    </span>
                    <span className="mt-0.5 block text-xs text-muted">Expires {expiryLabel(conversation.expires_at)}</span>
                  </span>
                </button>
                <button
                  type="button"
                  className="absolute right-2 top-2.5 inline-flex size-8 items-center justify-center rounded-lg text-muted opacity-100 transition hover:bg-red-50 hover:text-red-700 lg:opacity-0 lg:group-focus-within:opacity-100 lg:group-hover:opacity-100"
                  onClick={() => onDelete(conversation.id)}
                  aria-label={`Delete ${conversation.title}`}
                  title="Delete chat"
                >
                  <Trash2 className="size-4" aria-hidden="true" />
                </button>
              </motion.li>
            )
          })}
        </AnimatePresence>
      </ul>
    </aside>
  )
}
