import type { ProgressStage } from '../types/chat.ts'
import type { TripResponse } from '../types/trip.ts'
import { ApiError, apiErrorFromResponse, apiUrl } from './apiClient.ts'
import { createSseParser, type ParsedSseEvent } from './sseParser.ts'
import { tripsApi } from './tripsApi.ts'

export type TripStreamEvent =
  | { event: 'progress'; stage: ProgressStage; status: 'started' | 'completed' | 'degraded'; ts: string }
  | { event: 'completed'; trip_id: string; trip?: TripResponse }
  | { event: 'failed'; code: string; message: string }

const TERMINAL_EVENTS = new Set(['completed', 'failed'])
const PROGRESS_STAGES = new Set(['intent', 'research', 'planning', 'validation', 'response'])
const PROGRESS_STATUSES = new Set(['started', 'completed', 'degraded'])

function parseTripEvent(event: ParsedSseEvent): TripStreamEvent | null {
  try {
    const value = JSON.parse(event.data) as Record<string, unknown>
    if (
      value.event === 'progress'
      && typeof value.stage === 'string'
      && PROGRESS_STAGES.has(value.stage)
      && typeof value.status === 'string'
      && PROGRESS_STATUSES.has(value.status)
      && typeof value.ts === 'string'
    ) {
      return {
        event: 'progress',
        stage: value.stage as ProgressStage,
        status: value.status as 'started' | 'completed' | 'degraded',
        ts: value.ts,
      }
    }
    if (value.event === 'completed' && typeof value.trip_id === 'string') {
      return { event: 'completed', trip_id: value.trip_id, trip: value.trip as TripResponse | undefined }
    }
    if (value.event === 'failed' && typeof value.code === 'string' && typeof value.message === 'string') {
      return { event: 'failed', code: value.code, message: value.message }
    }
  } catch {
    return null
  }
  return null
}

function abortableDelay(milliseconds: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(signal.reason)
      return
    }
    const timer = window.setTimeout(resolve, milliseconds)
    signal.addEventListener(
      'abort',
      () => {
        window.clearTimeout(timer)
        reject(signal.reason)
      },
      { once: true },
    )
  })
}

export async function readTripEventStream(options: {
  eventsUrl: string
  signal: AbortSignal
  onEvent: (event: TripStreamEvent) => void
  maxReconnects?: number
}): Promise<TripStreamEvent | null> {
  const { eventsUrl, signal, onEvent, maxReconnects = 3 } = options
  let lastEventId: string | null = null

  for (let attempt = 0; attempt <= maxReconnects; attempt += 1) {
    if (attempt > 0) await abortableDelay(300 * 2 ** (attempt - 1), signal)

    let response: Response
    try {
      response = await fetch(apiUrl(eventsUrl), {
        credentials: 'include',
        headers: {
          Accept: 'text/event-stream',
          ...(lastEventId ? { 'Last-Event-ID': lastEventId } : {}),
        },
        signal,
      })
    } catch (error) {
      if (signal.aborted) throw error
      if (attempt === maxReconnects) return null
      continue
    }

    if (!response.ok) throw await apiErrorFromResponse(response)
    if (!response.body) {
      if (attempt === maxReconnects) return null
      continue
    }

    const parser = createSseParser()
    const reader = response.body.getReader()
    const decoder = new TextDecoder()

    const handle = (parsed: ParsedSseEvent[]): TripStreamEvent | null => {
      for (const item of parsed) {
        const event = parseTripEvent(item)
        if (!event) continue
        onEvent(event)
        if (TERMINAL_EVENTS.has(event.event)) return event
      }
      return null
    }

    let readFailed = false
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        const terminal = handle(parser.feed(decoder.decode(value, { stream: true })))
        lastEventId = parser.lastEventId ?? lastEventId
        if (terminal) {
          await reader.cancel()
          return terminal
        }
      }
    } catch (error) {
      lastEventId = parser.lastEventId ?? lastEventId
      if (signal.aborted) throw error
      readFailed = true
    }
    if (readFailed) continue

    const terminal = handle([
      ...parser.feed(decoder.decode()),
      ...parser.finish(),
    ])
    lastEventId = parser.lastEventId ?? lastEventId
    if (terminal) return terminal
  }

  return null
}

export async function pollTripResult(
  tripId: string,
  signal: AbortSignal,
  attempts = 4,
): Promise<TripResponse | null> {
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      return await tripsApi.get(tripId, signal)
    } catch (error) {
      if (signal.aborted) throw error
      if (!(error instanceof ApiError) || error.status !== 404) throw error
      if (attempt < attempts - 1) await abortableDelay(400 * (attempt + 1), signal)
    }
  }
  return null
}
