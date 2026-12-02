import { useSyncExternalStore } from 'react'

export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'devsafar-theme'
const listeners = new Set<() => void>()

function readStoredTheme(): Theme | null {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY)
    return value === 'light' || value === 'dark' ? value : null
  } catch {
    return null
  }
}

function systemTheme(): Theme {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

// The theme lives on <html data-theme="…"> so every page in the web app follows it.
// index.html sets it before React loads, so there is no light flash on refresh.
function applyTheme(theme: Theme) {
  if (typeof document === 'undefined') return
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

// First visit follows the device setting; after that the user's choice is remembered.
let current: Theme = typeof window === 'undefined' ? 'light' : readStoredTheme() ?? systemTheme()
applyTheme(current)

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

export function setTheme(theme: Theme) {
  current = theme
  applyTheme(theme)
  try {
    window.localStorage.setItem(STORAGE_KEY, theme)
  } catch {
    // Private mode can block storage; the theme still applies for this visit.
  }
  listeners.forEach((listener) => listener())
}

/** Text colours for JS animations (GSAP) that cannot read CSS variables. */
export const THEME_TEXT = {
  light: { muted: '#566a7c', teal: '#087f8c', faint: '#8ea0b0', strong: '#14293d' },
  dark: { muted: '#94a7b8', teal: '#4fd1d9', faint: '#5d7184', strong: '#e2eaf1' },
} as const

/** Day/night theme shared by every page in the web app. */
export function useTheme() {
  const theme = useSyncExternalStore(subscribe, () => current, () => 'light' as Theme)
  return {
    theme,
    toggleTheme: () => setTheme(theme === 'dark' ? 'light' : 'dark'),
  }
}
