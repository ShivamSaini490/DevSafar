import { AlertTriangle, Check, LoaderCircle } from 'lucide-react'
import type { PlanningProgress, ProgressStage, ProgressStatus } from '../../../types/chat.ts'

const STAGES = [
  { key: 'intent', label: 'Intent', detail: 'Understanding your request…' },
  { key: 'research', label: 'Research', detail: 'Checking routes and travel sources…' },
  { key: 'planning', label: 'Planning', detail: 'Building your trip options…' },
  { key: 'validation', label: 'Validation', detail: 'Checking your plan against your requirements…' },
  { key: 'response', label: 'Response', detail: 'Putting your reply together…' },
] as const satisfies ReadonlyArray<{ key: ProgressStage; label: string; detail: string }>

const STATUS_LABEL: Record<ProgressStatus, string> = {
  pending: 'Waiting',
  started: 'In progress',
  completed: 'Completed',
  degraded: 'Route data limited',
}

function hasFinished(status: ProgressStatus) {
  return status === 'completed' || status === 'degraded'
}

export function PlanningStageProgress({ progress }: { progress: PlanningProgress }) {
  const active = STAGES.find(({ key }) => progress[key] === 'started')
  const next = STAGES.find(({ key }) => progress[key] === 'pending')
  const current = active ?? next
  const finished = STAGES.filter(({ key }) => hasFinished(progress[key])).length

  return (
    <div className="rounded-2xl rounded-bl-md border border-line bg-linear-to-b from-white to-paper px-2.5 py-4 shadow-sm sm:mr-6 sm:px-5">
      <div className="flex items-center justify-between gap-2 px-1">
        <p className="text-sm font-semibold text-ink-soft">Planning progress</p>
        <p className="rounded-full bg-mint px-2 py-1 text-[10px] font-semibold tabular-nums text-teal-deep sm:px-2.5 sm:text-xs">
          {finished}/{STAGES.length} finished
        </p>
      </div>
      <ol aria-label="Planning stages" className="mt-4 grid grid-cols-5">
        {STAGES.map((stage, index) => {
          const status = progress[stage.key]
          const isCurrent = stage.key === current?.key
          const completed = status === 'completed'
          const partial = status === 'degraded'
          const previous = STAGES[index - 1]
          const statusLabel = partial && stage.key === 'planning'
            ? 'Live data limited'
            : isCurrent && status === 'pending' ? 'Up next' : STATUS_LABEL[status]

          return (
            <li key={stage.key} aria-current={isCurrent ? 'step' : undefined} className="relative flex min-w-0 flex-col items-center text-center">
              {previous && (
                <span aria-hidden="true" className={`absolute top-4 right-1/2 h-0.5 w-full sm:top-5 ${hasFinished(progress[previous.key]) ? 'bg-teal/40' : 'bg-line'}`} />
              )}
              <span aria-hidden="true" className={`relative z-10 grid size-8 place-items-center rounded-full border sm:size-10 ${
                isCurrent ? 'border-teal bg-white text-teal ring-4 ring-mint' :
                completed ? 'border-teal bg-teal text-white' :
                partial ? 'border-amber bg-ticket text-ink' :
                'border-line bg-white text-muted'
              }`}>
                {isCurrent ? <LoaderCircle className="size-4 motion-safe:animate-spin sm:size-5" /> :
                  completed ? <Check className="size-4 sm:size-5" strokeWidth={2.5} /> :
                  partial ? <AlertTriangle className="size-3.5 sm:size-4" /> :
                  <span className="size-1.5 rounded-full bg-line" />}
              </span>
              <span className={`mt-2 text-[10px] leading-tight font-semibold sm:text-xs ${isCurrent ? 'text-teal-deep' : 'text-ink-soft'}`}>
                {stage.label}
              </span>
              <span className="sr-only text-[10px] leading-tight text-muted sm:not-sr-only sm:mt-0.5">
                {statusLabel}
              </span>
            </li>
          )
        })}
      </ol>
      <p className="mt-3 border-t border-line px-1 pt-2.5 text-xs text-muted">
        {active?.detail ?? (next ? 'Getting the next step ready…' : 'Opening your reply…')}
      </p>
      {progress.research === 'degraded' && (
        <p className="mt-1 px-1 text-xs text-muted">
          Some route details are unavailable. The planner will use estimates where possible.
        </p>
      )}
    </div>
  )
}
