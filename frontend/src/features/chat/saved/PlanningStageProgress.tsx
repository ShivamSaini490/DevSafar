import type { PlanningProgress, ProgressStage } from '../../../types/chat.ts'

const STAGES: ProgressStage[] = ['intent', 'research', 'planning', 'validation', 'response']

export function PlanningStageProgress({ progress }: { progress: PlanningProgress }) {
  return (
    <div className="mr-6 rounded-2xl rounded-bl-md bg-paper px-4 py-3">
      <p className="mt-2 text-sm text-muted">Planning progress</p>
      <ul className="flex flex-col gap-4">
        {STAGES.map((stage) => (
          <li key={stage} className="eyebrow !text-[11px] text-teal">
            {stage} · {progress[stage]}
          </li>
        ))}
      </ul>
    </div>
  )
}
