import { describe, expect, it } from 'vitest'
import sampleTripJson from '../test-fixtures/trip.sample.json'
import type { AttractionOption, BookingLink, TripResponse } from '../types/trip.ts'
import {
  attractionDisplay,
  groupNotices,
  hotelBookingLinks,
  isTripResponse,
  orderedTransportGroups,
  safeBookingGroups,
  supplementalBudgetCategories,
  transportBookingLinks,
  tripLanguage,
  tripType,
} from './tripResult.ts'

function fixtureTrip(): TripResponse {
  const value: unknown = structuredClone(sampleTripJson)
  if (!isTripResponse(value)) throw new Error('The backend fixture is not a TripResponse')
  return value
}

function minimalTrip(overrides: Partial<TripResponse> = {}): TripResponse {
  const trip = fixtureTrip()
  return {
    ...trip,
    notices: [],
    warnings: [],
    assumptions: [],
    suggested_followups: [],
    route_legs: [],
    transport_options: [],
    hotels: [],
    attractions: [],
    itinerary_days: [],
    data_sources: [],
    destination_tips: [],
    booking_links: [],
    mode_comparison: [],
    weather: [],
    ...overrides,
  }
}

function booking(overrides: Partial<BookingLink>): BookingLink {
  return { ...fixtureTrip().booking_links[0], ...overrides }
}

describe('trip result helpers', () => {
  it('accepts the complete backend JSON fixture and exposes its nested contract', () => {
    const value: unknown = structuredClone(sampleTripJson)
    expect(isTripResponse(value)).toBe(true)
    if (!isTripResponse(value)) throw new Error('Expected a TripResponse')
    expect(value.transport_options.find((option) => option.mode === 'train')?.service_alternatives[0].train_number).toBe('12760')
    expect(value.weather).toHaveLength(3)
    expect(value.data_sources[0].reason).toBe('no_results')
  })

  it('groups structured notices by severity and uses warnings only for old trips', () => {
    const structured = groupNotices(minimalTrip({
      warnings: ['legacy duplicate'],
      notices: [
        { code: 'infeasible', severity: 'blocking', message: 'Blocked' },
        { code: 'default_travelers', severity: 'assumption', message: 'Assumed one' },
        { code: 'unknown_prices', severity: 'info', message: 'Unknown price' },
        { code: 'other_travel_option', severity: 'alternative', message: 'Try rail' },
      ],
    }))
    expect(structured.blocking.map((item) => item.message)).toEqual(['Blocked'])
    expect(structured.assumption.map((item) => item.message)).toEqual(['Assumed one'])
    expect(structured.info.map((item) => item.message)).toEqual(['Unknown price'])
    expect(structured.alternative.map((item) => item.message)).toEqual(['Try rail'])

    const legacy = groupNotices(minimalTrip({ notices: [], warnings: ['Old warning'] }))
    expect(legacy.info.map((item) => item.message)).toEqual(['Old warning'])
  })

  it('orders every route as flight, train, bus, road without repeating budget fares', () => {
    const trip = fixtureTrip()
    const firstGroup = orderedTransportGroups(trip)[0]
    expect(firstGroup.options.map((option) => option.mode)).toEqual(['flight', 'train', 'bus'])
    expect(firstGroup.fallbackLegs.map((leg) => leg.mode)).toEqual(['road'])

    const visibleCosts = supplementalBudgetCategories(trip.budget.categories)
    expect(visibleCosts.map((category) => category.name)).toEqual(['Food'])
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

  it('matches safe booking links only to their transport and hotel cards', () => {
    const current = fixtureTrip()
    const trainLink = booking({})
    const flightLink = booking({ provider: 'Flight Provider', mode: 'flight', url: 'https://flights.example.com/' })
    const hotelLink = booking({
      provider: 'Hotel Provider',
      mode: 'hotel',
      url: 'https://hotels.example.com/',
      origin: null,
      destination: current.hotels[0].destination,
      date: current.hotels[0].check_in,
      leg_index: null,
      stay_index: 0,
      check_in: current.hotels[0].check_in,
      check_out: current.hotels[0].check_out,
    })
    const trip = minimalTrip({
      hotels: current.hotels,
      booking_links: [trainLink, flightLink, hotelLink, { ...flightLink, url: 'javascript:alert(1)' }],
    })

    expect(transportBookingLinks(trip, 'train', trainLink.origin!, trainLink.destination, trainLink.date).map((link) => link.provider)).toEqual(['IRCTC'])
    expect(transportBookingLinks(trip, 'flight', flightLink.origin!, flightLink.destination, flightLink.date).map((link) => link.provider)).toEqual(['Flight Provider'])
    expect(transportBookingLinks(trip, 'bus', trainLink.origin!, trainLink.destination, trainLink.date)).toEqual([])
    expect(hotelBookingLinks(trip, 0).map((link) => link.provider)).toEqual(['Hotel Provider'])
  })

  it('hides stub attractions and returns a destination fallback with source reason', () => {
    const current = fixtureTrip()
    const stub = {
      ...current.attractions[0],
      destination: 'Delhi',
      name: 'Stub attraction in Delhi',
      category: null,
      description: 'Unavailable',
      entry_fee: { ...current.attractions[0].entry_fee, source: 'stub', provider: 'stub' },
      source_url: null,
      additional_source_urls: [],
      source_domain: null,
    } satisfies AttractionOption
    const display = attractionDisplay(minimalTrip({
      requirements: { ...current.requirements, destinations: ['Delhi'] },
      attractions: [stub],
      data_sources: [{
        ...current.data_sources[0],
        name: 'tavily',
        price_type: 'unknown',
        status: 'degraded',
        reason: 'timeout',
        reason_text: null,
      }],
    }))
    expect(display.attractions).toEqual([])
    expect(display.fallbacks).toEqual([{ destination: 'Delhi', reason: 'timeout', reasonText: null }])
  })

  it('keeps helpers compatible with trips saved before the new fields existed', () => {
    const oldTrip = minimalTrip()
    const oldRecord = oldTrip as unknown as Record<string, unknown>
    const oldRequirements = oldTrip.requirements as unknown as Record<string, unknown>
    delete oldRecord.trip_type
    delete oldRecord.trip_type_reason
    delete oldRecord.language
    delete oldRecord.notices
    delete oldRecord.weather
    delete oldRecord.destination_tips
    delete oldRecord.mode_comparison
    delete oldRecord.suggested_followups
    delete oldRequirements.trip_type
    delete oldRequirements.trip_type_reason
    delete oldRequirements.language
    oldRequirements.return_to_origin = true

    expect(tripLanguage(oldTrip)).toBe('en')
    expect(tripType(oldTrip)).toBe('round_trip')
    expect(groupNotices(oldTrip)).toEqual({ blocking: [], assumption: [], info: [], alternative: [] })
    expect(safeBookingGroups(oldTrip)).toEqual([])
    expect(orderedTransportGroups(oldTrip)).toEqual([])
  })
})
