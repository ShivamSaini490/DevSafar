import { describe, expect, it } from 'vitest'
import type { AttractionOption, BookingLink, TripResponse } from '../types/trip.ts'
import {
  attractionDisplay,
  groupNotices,
  safeBookingGroups,
  tripLanguage,
  tripType,
} from './tripResult.ts'

function minimalTrip(overrides: Partial<TripResponse> = {}): TripResponse {
  return {
    trip_id: 'trip-1',
    status: 'completed',
    requirements: {
      origin: 'Hyderabad',
      destinations: ['Delhi'],
      start_date: null,
      end_date: null,
      travelers: 1,
      budget: null,
      return_deadline: null,
      preferences: [],
      ambiguities: [],
    },
    feasible: null,
    warnings: [],
    route_legs: [],
    transport_options: [],
    hotels: [],
    attractions: [],
    itinerary_days: [],
    budget: {
      currency: 'INR',
      total_estimated: null,
      known_subtotal: '0',
      unknown_categories: [],
      price_type: 'unknown',
      categories: [],
    },
    data_sources: [],
    destination_tips: [],
    booking_links: [],
    ...overrides,
  }
}

function booking(overrides: Partial<BookingLink>): BookingLink {
  return {
    provider: 'Provider',
    mode: 'flight',
    label: 'Search',
    url: 'https://example.com/search',
    origin: 'Hyderabad',
    destination: 'Delhi',
    date: '2026-11-10',
    leg_index: 0,
    stay_index: null,
    check_in: null,
    check_out: null,
    link_type: 'search_page',
    price_known: false,
    note: 'Not a confirmed booking.',
    ...overrides,
  }
}

describe('trip result helpers', () => {
  it('groups structured notices and uses warnings only for old trips', () => {
    const structured = groupNotices(minimalTrip({
      warnings: ['legacy duplicate'],
      notices: [{ code: 'infeasible', severity: 'blocking', message: 'Blocked' }],
    }))
    expect(structured.blocking.map((item) => item.message)).toEqual(['Blocked'])
    expect(structured.info).toEqual([])

    const legacy = groupNotices(minimalTrip({ warnings: ['Old warning'] }))
    expect(legacy.info.map((item) => item.message)).toEqual(['Old warning'])
  })

  it('deduplicates booking links by block and removes unsafe links', () => {
    const trip = minimalTrip({
      booking_links: [
        booking({}),
        booking({}),
        booking({ url: 'javascript:alert(1)' }),
        booking({ mode: 'hotel', leg_index: null, stay_index: 0, check_in: '2026-11-10', check_out: '2026-11-12' }),
        booking({ mode: 'hotel', leg_index: null, stay_index: 1, check_in: '2026-11-10', check_out: '2026-11-12' }),
      ],
    })
    const groups = safeBookingGroups(trip)
    expect(groups).toHaveLength(2)
    expect(groups[0].links).toHaveLength(1)
    expect(groups[1].links).toHaveLength(1)
    expect(groups.flatMap((group) => group.links).every((link) => link.url.startsWith('https://'))).toBe(true)
  })

  it('hides stub attractions and returns a destination fallback with source reason', () => {
    const stub = {
      destination: 'Delhi',
      name: 'Stub attraction in Delhi',
      category: null,
      description: 'Unavailable',
      entry_fee: {
        amount: null,
        currency: 'INR',
        price_type: 'unknown',
        source: 'stub',
        fetched_at: '2026-11-04T00:00:00Z',
      },
      opening_hours: null,
      source_url: null,
      additional_source_urls: [],
      source_domain: null,
      fetched_at: '2026-11-04T00:00:00Z',
    } satisfies AttractionOption
    const display = attractionDisplay(minimalTrip({
      attractions: [stub],
      data_sources: [{
        name: 'tavily',
        price_type: 'unknown',
        fetched_at: '2026-11-04T00:00:00Z',
        status: 'degraded',
        reason: 'timeout',
      }],
    }))
    expect(display.attractions).toEqual([])
    expect(display.fallbacks).toEqual([{ destination: 'Delhi', reason: 'timeout', reasonText: undefined }])
  })

  it('keeps old trips without new fields compatible', () => {
    const oldTrip = minimalTrip({ destination_tips: undefined })
    oldTrip.requirements.return_to_origin = true
    expect(tripLanguage(oldTrip)).toBe('en')
    expect(tripType(oldTrip)).toBe('round_trip')
    expect(groupNotices(oldTrip)).toEqual({ blocking: [], assumption: [], info: [], alternative: [] })
    expect(safeBookingGroups(oldTrip)).toEqual([])
  })
})
