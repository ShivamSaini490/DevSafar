import type { ChatMessage } from './conversation.ts'
import type { Language, TripResponse, TripStatus } from './trip.ts'

export type { TripStatus }

/** Only the trip fields the landing page reads. The full contract lives in backend/app/schemas/trip.py. */
export interface TripSummary {
  trip_id: string
  status: TripStatus
  feasible: boolean | null
  warnings: string[]
}

export interface TemporaryChatRequest {
  temp_session_id: string
  temp_token: string | null
  content: string
}

export interface TemporaryChatResponse {
  assistant_message: string
  language: Language
  temp_token: string | null
  context_message_count: number
  expires_in_seconds: number
  trip: TripResponse
}

export type ProgressStage = 'intent' | 'research' | 'planning' | 'validation' | 'response'
export type ProgressStatus = 'pending' | 'started' | 'completed' | 'degraded'
export type PlanningProgress = Record<ProgressStage, ProgressStatus>

export interface PlannerMessage extends Pick<ChatMessage, 'id' | 'role' | 'content'> {
  language?: Language | null
  trip?: TripResponse
}

export const INITIAL_PLANNING_PROGRESS: PlanningProgress = {
  intent: 'pending',
  research: 'pending',
  planning: 'pending',
  validation: 'pending',
  response: 'pending',
}
