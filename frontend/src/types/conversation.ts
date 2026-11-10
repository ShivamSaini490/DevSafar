import type { Language, TripResponse } from './trip.ts'

export interface Conversation {
  id: string
  owner_id: string
  title: string
  created_at: string
  expires_at: string
}

export interface ChatMessage {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  language: Language | null
  created_at: string
  trip?: TripResponse
}

export interface AsyncPlanningResponse {
  user_message: ChatMessage
  trip_id: string
  status: 'running'
  events_url: string
}

export interface MessageTurnResponse {
  user_message: ChatMessage
  assistant_message: ChatMessage
  trip: TripResponse
}
