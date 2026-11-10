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
    <aside className="flex h-fit min-w-0 flex-col rounded-3xl bg-mint p-5 sm:p-6 lg:sticky lg:top-6 lg:max-h-[calc(100svh-10rem)] lg:overflow-y-auto">
      <h2 className="font-display text-2xl font-bold tracking-tight text-ink-soft">Saved chats</h2>
      <p className="mt-1 text-sm text-muted">Your account chats expire after 7 days.</p>
      <Button type="button" className="mt-5 w-full" onClick={onCreate}>New chat</Button>
      <ul className="mt-5 flex gap-3 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible">
        {conversations.map((conversation) => (
          <li key={conversation.id} className="min-w-64 rounded-xl bg-white px-4 py-3 text-sm text-ink-soft lg:min-w-0">
            <button
              type="button"
              aria-current={conversation.id === activeConversationId ? 'page' : undefined}
              className="font-medium text-teal hover:underline"
              onClick={() => onSelect(conversation.id)}
            >
              {conversation.title}
            </button>
            <p className="mt-2 text-xs text-muted">Expires {expiryLabel(conversation.expires_at)}</p>
            <button
              type="button"
              className="mt-1 font-medium text-teal hover:underline"
              onClick={() => onDelete(conversation.id)}
              aria-label={`Delete ${conversation.title}`}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </aside>
  )
}
