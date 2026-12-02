import { AnimatePresence, motion } from 'framer-motion'
import { Moon, Sun } from 'lucide-react'
import type { Theme } from '../../hooks/useTheme.ts'

/** Day/night switch: a sliding knob with a sun or moon that swaps with a small spin. */
export function ThemeToggle({ theme, onToggle }: { theme: Theme; onToggle: () => void }) {
  const isDark = theme === 'dark'
  return (
    <button
      type="button"
      role="switch"
      aria-checked={isDark}
      aria-label={isDark ? 'Switch to day theme' : 'Switch to night theme'}
      title={isDark ? 'Day theme' : 'Night theme'}
      onClick={onToggle}
      className={`relative inline-flex h-9 w-16 shrink-0 items-center rounded-full border p-1 transition-colors duration-300 ${
        isDark ? 'border-indigo-400/40 bg-indigo-950' : 'border-amber-200 bg-amber-50'
      }`}
    >
      <span className="sr-only">{isDark ? 'Night theme on' : 'Day theme on'}</span>
      {/* Little stars in the night track. */}
      <span
        className={`pointer-events-none absolute left-2.5 top-2 size-1 rounded-full bg-white/80 transition-opacity duration-300 ${isDark ? 'opacity-100' : 'opacity-0'}`}
        aria-hidden="true"
      />
      <span
        className={`pointer-events-none absolute bottom-2 left-4 size-0.5 rounded-full bg-white/70 transition-opacity duration-300 ${isDark ? 'opacity-100' : 'opacity-0'}`}
        aria-hidden="true"
      />
      <motion.span
        layout
        transition={{ type: 'spring', stiffness: 500, damping: 32 }}
        className={`relative grid size-7 place-items-center rounded-full shadow-md ${
          isDark ? 'ml-auto bg-indigo-500 text-white' : 'bg-amber-400 text-white'
        }`}
        aria-hidden="true"
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.span
            key={theme}
            initial={{ rotate: -90, scale: 0.4, opacity: 0 }}
            animate={{ rotate: 0, scale: 1, opacity: 1 }}
            exit={{ rotate: 90, scale: 0.4, opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="grid place-items-center"
          >
            {isDark ? <Moon className="size-4" /> : <Sun className="size-4" />}
          </motion.span>
        </AnimatePresence>
      </motion.span>
    </button>
  )
}
