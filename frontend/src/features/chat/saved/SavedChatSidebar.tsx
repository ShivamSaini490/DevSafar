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
    <aside className="hidden flex-col justify-center rounded-3xl bg-mint p-12 lg:flex">
      <h2 className="font-display text-3xl font-bold tracking-tight text-ink-soft">Saved chats</h2>
      <p className="mt-2 text-lg text-muted">Your account chats expire after 7 days.</p>
      <Button type="button" onClick={onCreate}>New chat</Button>
      <ul className="mt-8 flex max-w-xs flex-col gap-3">
        {conversations.map((conversation) => (
          <li key={conversation.id} className="rounded-xl bg-white px-5 py-3 text-base text-ink-soft">
            <button
              type="button"
              aria-current={conversation.id === activeConversationId ? 'page' : undefined}
              className="font-medium text-teal hover:underline"
              onClick={() => onSelect(conversation.id)}
            >
              {conversation.title}
            </button>
            <p className="mt-3 text-muted">Expires {expiryLabel(conversation.expires_at)}</p>
            <button
              type="button"
              className="font-medium text-teal hover:underline"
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
