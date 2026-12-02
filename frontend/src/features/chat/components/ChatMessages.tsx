import { motion, useReducedMotion } from 'framer-motion'
import { AlertTriangle, Compass } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { AnimationEvent, ReactNode } from 'react'
import type { PlannerMessage, TripSummary } from '../../../types/chat.ts'
import { FocusedTransportActions, TripResultView } from '../../itinerary/TripResultView.tsx'

function tripStatusLabel(trip: TripSummary): string {
  if (trip.status === 'needs_clarification') return 'Needs a detail from you'
  if (trip.status === 'failed') return 'Could not finish this plan'
  if (trip.feasible === true) return 'Passed the feasibility checks'
  if (trip.feasible === false) return 'Not feasible as requested'
  return 'Feasibility not confirmed'
}

function statusTone(trip: TripSummary): string {
  if (trip.status === 'failed' || trip.feasible === false) return 'bg-red-50 text-red-800 ring-red-200'
  if (trip.feasible === true) return 'bg-mint text-teal-deep ring-teal/20'
  return 'bg-amber/15 text-ink-soft ring-amber/40'
}

const EASE = [0.22, 1, 0.36, 1] as const

function AssistantAvatar() {
  return (
    <span className="mt-0.5 inline-flex size-9 shrink-0 items-center justify-center rounded-full bg-linear-to-br from-teal to-teal-deep text-white shadow-sm ring-4 ring-mint">
      <Compass className="size-[18px]" aria-hidden="true" />
    </span>
  )
}

// Reveals the reply word by word. Long replies speed up so typing never takes more than ~1.8s.
function TypewriterText({ text, onTick, onDone }: { text: string; onTick?: () => void; onDone: () => void }) {
  const tokens = text.split(/(\s+)/)
  const [shown, setShown] = useState(0)
  const doneRef = useRef(onDone)
  const tickRef = useRef(onTick)

  useEffect(() => {
    doneRef.current = onDone
    tickRef.current = onTick
  })

  useEffect(() => {
    const perTick = Math.max(1, Math.ceil(tokens.length / 60))
    const timer = window.setInterval(() => {
      setShown((current) => {
        const next = Math.min(tokens.length, current + perTick)
        if (next >= tokens.length) {
          window.clearInterval(timer)
          window.setTimeout(() => doneRef.current(), 120)
        }
        return next
      })
      tickRef.current?.()
    }, 30)
    return () => window.clearInterval(timer)
  }, [tokens.length])

  const isTyping = shown < tokens.length
  return (
    <>
      {tokens.slice(0, shown).join('')}
      {isTyping && <span className="typing-caret" aria-hidden="true" />}
      {/* Screen readers get the full reply at once. */}
      <span className="sr-only">{isTyping ? text : ''}</span>
    </>
  )
}

function Message({ message, animate, onTick, onFillFollowup }: {
  message: PlannerMessage
  animate: boolean
  onTick?: () => void
  onFillFollowup?: (text: string) => void
}) {
  const reduceMotion = useReducedMotion()
  const shouldAnimate = animate && !reduceMotion
  const [typed, setTyped] = useState(false)

  if (message.role === 'user') {
    return (
      <motion.p
        initial={{ opacity: 0, y: 10, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.3, ease: EASE }}
        className="ml-10 max-w-[85%] self-end whitespace-pre-wrap rounded-2xl rounded-br-md bg-linear-to-br from-teal to-teal-deep px-4 py-2.5 text-white shadow-sm"
      >
        {message.content}
      </motion.p>
    )
  }

  const lookup = message.trip?.assistant_reply ? message.trip : undefined
  const trip = lookup ? undefined : message.trip
  const showRest = typed || !shouldAnimate
  return (
    <motion.div
      initial={shouldAnimate ? { opacity: 0, y: 16 } : false}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: EASE }}
      className={`flex gap-3 ${shouldAnimate ? 'answer-animate' : ''}`}
    >
      <AssistantAvatar />
      <div className="flex min-w-0 flex-1 flex-col gap-2.5">
        <p className="eyebrow !text-[11px] text-muted">DevSafar</p>
        <p className="whitespace-pre-wrap rounded-2xl rounded-tl-md border border-line bg-paper px-4 py-3 leading-relaxed text-ink-soft">
          {shouldAnimate && !typed
            ? <TypewriterText text={message.content} onTick={onTick} onDone={() => setTyped(true)} />
            : message.content}
        </p>
        {showRest && trip && !trip.notices?.length && (
          <motion.div
            initial={shouldAnimate ? { opacity: 0, y: -6 } : false}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, ease: EASE }}
            className="flex flex-col gap-2.5"
          >
            <span className={`w-fit rounded-full px-3 py-1 text-xs font-semibold ring-1 ${statusTone(trip)}`}>
              {tripStatusLabel(trip)}
            </span>
            {trip.warnings.map((warning) => (
              <p key={warning} className="flex gap-2 rounded-xl border border-amber/40 bg-amber/10 px-3 py-2 text-sm text-ink-soft">
                <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber" aria-hidden="true" />
                {warning}
              </p>
            ))}
          </motion.div>
        )}
        {showRest && trip && <TripResultView trip={trip} onFillFollowup={onFillFollowup} />}
        {showRest && lookup && <FocusedTransportActions trip={lookup} />}
      </div>
    </motion.div>
  )
}

interface ChatMessagesProps {
  messages: PlannerMessage[]
  isSending: boolean
  loadingIndicator?: ReactNode
  error: string | null
  onFillFollowup?: (text: string) => void
}

export function ChatMessages({ messages, isSending, loadingIndicator, error, onFillFollowup }: ChatMessagesProps) {
  const endRef = useRef<HTMLDivElement>(null)
  // Only replies that arrive while the user is chatting animate.
  // Saved history and switching chats show instantly.
  const [freshIds, setFreshIds] = useState<ReadonlySet<string>>(() => new Set())
  const knownIdsRef = useRef<Set<string>>(new Set(messages.map((message) => message.id)))
  const wasSendingRef = useRef(isSending)

  useLayoutEffect(() => {
    const known = knownIdsRef.current
    const added = messages.filter((message) => message.role === 'assistant' && !known.has(message.id))
    if (added.length && (isSending || wasSendingRef.current)) {
      setFreshIds((current) => new Set([...current, ...added.map((message) => message.id)]))
    }
    knownIdsRef.current = new Set(messages.map((message) => message.id))
    wasSendingRef.current = isSending
  }, [messages, isSending])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, isSending, error])

  function followTyping() {
    endRef.current?.scrollIntoView({ block: 'end' })
  }

  // As each answer card starts unrolling, scroll just enough to keep it in view.
  function followCard(event: AnimationEvent<HTMLDivElement>) {
    if (event.animationName !== 'answer-card-wipe') return
    const card = event.target as HTMLElement
    const tall = card.offsetHeight > window.innerHeight * 0.6
    card.scrollIntoView({ behavior: 'smooth', block: tall ? 'start' : 'nearest' })
  }

  return (
    <div className="flex flex-col gap-6" aria-live="polite" onAnimationStart={followCard}>
      {messages.map((message) => (
        <Message
          key={message.id}
          message={message}
          animate={freshIds.has(message.id)}
          onTick={followTyping}
          onFillFollowup={onFillFollowup}
        />
      ))}

      {isSending && (
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3, ease: EASE }}
          className="flex gap-3"
        >
          <motion.span
            animate={{ rotate: 360 }}
            transition={{ duration: 6, repeat: Infinity, ease: 'linear' }}
            className="inline-flex"
          >
            <AssistantAvatar />
          </motion.span>
          <div className="min-w-0 flex-1">
            {loadingIndicator ?? (
              <div className="rounded-2xl rounded-tl-md border border-line bg-paper px-4 py-3">
                <div className="flex items-center gap-1.5" aria-hidden="true">
                  {[0, 1, 2].map((dot) => (
                    <motion.span
                      key={dot}
                      className="size-2 rounded-full bg-teal"
                      animate={{ y: [0, -5, 0], opacity: [0.4, 1, 0.4] }}
                      transition={{ duration: 0.9, repeat: Infinity, delay: dot * 0.15, ease: 'easeInOut' }}
                    />
                  ))}
                </div>
                <p className="mt-2 text-sm text-muted">Preparing your reply…</p>
              </div>
            )}
          </div>
        </motion.div>
      )}

      {error && (
        <motion.p
          role="alert"
          initial={{ opacity: 0, x: -6 }}
          animate={{ opacity: 1, x: [-6, 6, -3, 0] }}
          transition={{ duration: 0.4 }}
          className="flex gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </motion.p>
      )}
      <div ref={endRef} />
    </div>
  )
}
