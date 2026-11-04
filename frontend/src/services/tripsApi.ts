import type { TripResponse } from '../types/trip.ts'
import { apiRequest } from './apiClient.ts'

export const tripsApi = {
  get: (tripId: string, signal?: AbortSignal) =>
    apiRequest<TripResponse>(`/api/v1/trips/${tripId}`, { signal }),
}
