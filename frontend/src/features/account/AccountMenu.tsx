import { LogOut, MessageSquareX, UserRound } from 'lucide-react'
import { useState } from 'react'
import type { User } from '../../types/auth.ts'
import { ACCOUNT_MENU_LABELS, accountInitial } from './account.ts'

interface AccountMenuProps {
  user: User
  onProfile: () => void
  onClearAll: () => void
  onLogout: () => void
  isClearing?: boolean
  isLoggingOut?: boolean
}

export function AccountMenu({
  user,
  onProfile,
  onClearAll,
  onLogout,
  isClearing = false,
  isLoggingOut = false,
}: AccountMenuProps) {
  const [isOpen, setIsOpen] = useState(false)

  function choose(action: () => void) {
    setIsOpen(false)
    action()
  }

  return (
    <div className="relative">
      <button
        type="button"
        aria-label="Open account menu"
        aria-expanded={isOpen}
        className="inline-flex h-10 items-center gap-2 rounded-xl px-2 text-sm font-semibold text-ink-soft hover:bg-mint"
        onClick={() => setIsOpen((current) => !current)}
      >
        <span className="inline-flex size-8 items-center justify-center rounded-full bg-teal text-white">
          {accountInitial(user.name)}
        </span>
        <span className="hidden max-w-40 truncate sm:block">{user.name}</span>
      </button>

      {isOpen && (
        <div
          role="menu"
          className="absolute right-0 top-12 z-30 w-56 rounded-2xl border border-line bg-white p-2 shadow-lg"
        >
          <button
            type="button"
            role="menuitem"
            className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium text-ink-soft hover:bg-mint"
            onClick={() => choose(onProfile)}
          >
            <UserRound className="size-5" aria-hidden="true" />
            {ACCOUNT_MENU_LABELS[0]}
          </button>
          <button
            type="button"
            role="menuitem"
            className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium text-ink-soft hover:bg-mint disabled:opacity-60"
            disabled={isClearing}
            onClick={() => choose(onClearAll)}
          >
            <MessageSquareX className="size-5" aria-hidden="true" />
            {isClearing ? 'Clearing chats…' : ACCOUNT_MENU_LABELS[1]}
          </button>
          <button
            type="button"
            role="menuitem"
            className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium text-ink-soft hover:bg-mint disabled:opacity-60"
            disabled={isLoggingOut}
            onClick={() => choose(onLogout)}
          >
            <LogOut className="size-5" aria-hidden="true" />
            {isLoggingOut ? 'Logging out…' : ACCOUNT_MENU_LABELS[2]}
          </button>
        </div>
      )}
    </div>
  )
}
