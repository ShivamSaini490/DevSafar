import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ChatMessages } from '../features/chat/components/ChatMessages.tsx'
import { TripResultView } from '../features/itinerary/TripResultView.tsx'
import sampleTripJson from '../test-fixtures/trip.sample.json'
import type { AttractionOption, BookingLink, TripResponse } from '../types/trip.ts'
import {
  attractionDisplay,
  drivingDirectionsUrl,
  groupNotices,
  hotelStayResults,
  isTripResponse,
  orderedTransportGroups,
  safeBookingGroups,
  supplementalBudgetCategories,
  transportBookingLinks,
  tripLanguage,
  tripType,
  tripVerificationLabel,
  upcomingWeather,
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
  it.each([
    ['flight', 'Skyscanner', 'https://www.skyscanner.co.in/', 'plane'],
    ['train', 'IRCTC', 'https://www.irctc.co.in/nget/train-search', 'train-front'],
    ['bus', 'redBus', 'https://www.redbus.in/', 'bus-front'],
    ['road', 'MakeMyTrip Cabs', 'https://www.makemytrip.com/car-rental/', 'car-front'],
  ] as const)('shows %s booking actions directly in the chat reply', (mode, provider, url, icon) => {
    const leg = {
      ...fixtureTrip().route_legs[0], mode, origin: 'Delhi', destination: 'Hyderabad', travel_date: '2026-12-01',
    }
    const link = booking({
      mode, provider, url, label: `Search on ${provider}`, origin: leg.origin,
      destination: leg.destination, date: leg.travel_date, leg_index: 0,
    })
    const trip = minimalTrip({
      assistant_reply: 'Check current fares with the provider.',
      route_legs: [leg],
      booking_links: [
        link,
        { ...link, provider: 'Wrong date', date: '2026-12-02', url: 'https://www.makemytrip.com/' },
        { ...link, provider: 'Unsafe link', url: 'javascript:alert(1)' },
      ],
    })
    const html = renderToStaticMarkup(createElement(ChatMessages, {
      messages: [{ id: 'lookup', role: 'assistant', content: trip.assistant_reply!, trip }],
      isSending: false,
      error: null,
    }))

    expect(html).toContain(`href="${url}"`)
    expect(html).toContain(`aria-label="Search on ${provider}"`)
    expect(html).toContain(`lucide-${icon}`)
    expect(html).not.toMatch(/Trip summary|Wrong date|Unsafe link|Feasibility not confirmed/)
    if (mode === 'road') expect(html).toContain('origin=Delhi&amp;destination=Hyderabad')
    else expect(html).not.toContain('www.google.com/maps/dir')
  })

  it('distinguishes a listed segment from a checked trip', () => {
    const flight = {
      ...fixtureTrip().transport_options.find((option) => option.mode === 'flight')!,
      availability: 'listed_in_search' as const,
    }
    const road = { ...flight, mode: 'road' as const, origin: 'Jewar', destination: 'Govardhan' }
    const trip = minimalTrip({
      language: 'hinglish', feasible: null,
      connecting_routes: [{
        origin: 'Hyderabad', destination: 'Govardhan', local_airport_code: null, local_station_code: 'GDO',
        trains: [], flights: [{
          hub_code: 'DXN', hub_name: 'Noida International Airport', distance_to_destination_km: '74.2',
          segments: [flight, road], road_fallback: road,
        }],
      }],
    })
    expect(tripVerificationLabel(trip)).toBe('Service listed hai · transfer check baaki')
    expect(tripVerificationLabel({ ...trip, feasible: true })).toBe('Route checks pass hue')
    expect(tripVerificationLabel({ ...trip, connecting_routes: [] })).toBe('Trip estimate')
  })

  it('shows Flight, Train, Bus and By road even when only connecting rail data is available', () => {
    const train = {
      ...fixtureTrip().transport_options.find((option) => option.mode === 'train')!,
      origin: 'Hyderabad', destination: 'Mathura', destination_hub_code: 'MTJ',
    }
    const road = { ...train, mode: 'road' as const, origin: 'Mathura', destination: 'Goverdhan' }
    const trip = minimalTrip({
      connecting_routes: [{
        origin: 'Hyderabad', destination: 'Goverdhan', local_airport_code: null, local_station_code: 'GDO',
        flights: [],
        trains: [{
          hub_code: 'MTJ', hub_name: 'Mathura Junction', distance_to_destination_km: '21',
          segments: [train, road], road_fallback: road,
        }],
      }],
    })
    const html = renderToStaticMarkup(createElement(TripResultView, { trip }))
    const modes = Array.from(html.matchAll(/<section aria-label="(Flight|Train|Bus|By road)">/g), (match) => match[1])
    expect(modes).toEqual(['Flight', 'Train', 'Bus', 'By road'])
    expect(html).toContain('Mathura Junction (MTJ)')
    expect(html).toContain('Local station: GDO')
    expect(html).toContain('origin=Mathura&amp;destination=Goverdhan')
    const focusedHtml = renderToStaticMarkup(createElement(TripResultView, {
      trip: {
        ...trip,
        requirements: { ...trip.requirements, preferred_modes: ['train'] },
        response_focus: { kind: 'mode', modes: ['train'] },
      },
    }))
    expect(focusedHtml).toContain('aria-label="Train"')
    expect(focusedHtml).toContain('Mathura Junction (MTJ)')
    expect(focusedHtml).not.toMatch(/aria-label="(Flight|Bus|By road)"/)
    expect(focusedHtml).not.toContain('Trip summary')
  })

  it('explains which fares fit ₹5,000 and only expands the eligible modes', () => {
    const trip = fixtureTrip()
    const flight = trip.transport_options.find((option) => option.mode === 'flight')!
    const flightFare = { ...flight.price, amount: '9320' }
    const trainFare = { ...flight.price, amount: null, amount_min: '1200', amount_max: '2000', price_type: 'estimate' as const, status: 'formula_estimate' as const }
    const train = { ...flight, mode: 'train' as const, price: trainFare }
    const unknownFare = { ...flight.price, amount: null, amount_min: null, amount_max: null, price_type: 'unknown' as const, status: 'unavailable' as const }
    const row = trip.mode_comparison[0]
    const focused: TripResponse = {
      ...trip,
      requirements: { ...trip.requirements, budget: '5000' },
      response_focus: { kind: 'budget', modes: ['train'] },
      transport_options: [{ ...flight, price: flightFare }, train],
      mode_comparison: [
        {
          ...row, mode: 'flight', recommended: true, transport_price: flightFare,
          total_price: { ...row.total_price, amount: null, amount_min: '9970', amount_max: '10720' },
          budget_fit: { transport: 'over_budget', trip: 'over_budget', remaining_after_transport_min: null, remaining_after_transport_max: null },
        },
        {
          ...row, mode: 'train', recommended: false, transport_price: trainFare,
          total_price: { ...row.total_price, amount: null, amount_min: '1850', amount_max: '3400' },
          budget_fit: { transport: 'within_budget', trip: 'within_budget', remaining_after_transport_min: '3000', remaining_after_transport_max: '3800' },
        },
        {
          ...row, mode: 'bus', recommended: false, transport_price: unknownFare, total_price: unknownFare,
          budget_fit: { transport: 'unknown', trip: 'unknown', remaining_after_transport_min: null, remaining_after_transport_max: null },
        },
      ],
    }
    const html = renderToStaticMarkup(createElement(TripResultView, { trip: focused }))
    expect(html).toContain('aria-label="Train"')
    expect(html).toContain('₹5,000')
    expect(html).toContain('₹9,320')
    expect(html).toContain('Budget se upar')
    expect(html).toContain('₹1,200 - ₹2,000')
    expect(html).toContain('₹1,850 - ₹3,400')
    expect(html).toContain('₹3,000 - ₹3,800')
    expect(html).toContain('Train ka fare estimate hai')
    expect(html).toContain('Kharcha abhi unknown')
    expect(html).not.toMatch(/Trip summary|>Hotels<|>Attractions<|aria-label="(Flight|Bus|By road)"/)

    const legacy = renderToStaticMarkup(createElement(TripResultView, {
      trip: { ...focused, mode_comparison: [], response_focus: { kind: 'budget', modes: [] } },
    }))
    expect(legacy).toContain('har mode ka budget comparison available nahi hai')
    expect(legacy).not.toContain('aria-label="Train"')
  })

  it('opens a fixed Google Maps origin with encoded route fields', () => {
    const url = new URL(drivingDirectionsUrl('Delhi & Old Delhi', 'Goa #1'))
    expect(url.origin + url.pathname).toBe('https://www.google.com/maps/dir/')
    expect(Object.fromEntries(url.searchParams)).toEqual({
      api: '1', origin: 'Delhi & Old Delhi', destination: 'Goa #1', travelmode: 'driving',
    })
  })

  it('keeps one hotel summary and all booking links for the same stay', () => {
    const trip = fixtureTrip()
    const hotel = trip.hotels[0]
    const summary = {
      destination: hotel.destination, check_in: hotel.check_in, check_out: hotel.check_out,
      average_nightly: '1000.00', minimum_nightly: '900', maximum_nightly: '1100',
      sample_count: 2, basis: 'estimate' as const, price_type: 'estimate' as const,
      sources: ['tier_assumption'], observed_at: null, fetched_at: null,
    }
    const hotelLink = booking({
      mode: 'hotel', origin: null, destination: hotel.destination, date: hotel.check_in,
      leg_index: null, stay_index: 0, check_in: hotel.check_in, check_out: hotel.check_out,
    })
    const rows = hotelStayResults({
      ...trip, hotel_price_summaries: [summary],
      booking_links: [hotelLink, { ...hotelLink, provider: 'OYO', url: 'https://www.oyorooms.com/' }],
    })
    expect(rows).toHaveLength(1)
    expect(rows[0].summary?.average_nightly).toBe('1000.00')
    expect(rows[0].links).toHaveLength(2)
  })

  it('shows the remaining trip weather window when reopening a saved trip', () => {
    const trip = fixtureTrip()
    const now = new Date('2026-11-10T19:00:00Z')
    trip.weather.push({ ...trip.weather[0], date: '2026-11-13' }, { ...trip.weather[0], date: '2026-11-14' })
    expect(upcomingWeather(trip, now).map((forecast) => forecast.date)).toEqual(['2026-11-11', '2026-11-12', '2026-11-13'])
    expect(upcomingWeather(trip, new Date('2026-11-14T00:00:00Z'))).toEqual([])
    expect(upcomingWeather(minimalTrip(), now)).toEqual([])
  })

  it('shows departure and the next three calendar days for a one-day trip across New Year', () => {
    const trip = fixtureTrip()
    trip.requirements.start_date = trip.requirements.end_date = '2026-12-30'
    const dates = ['2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03']
    trip.weather = dates.map((date) => ({ ...trip.weather[0], date }))

    expect(upcomingWeather(trip, new Date('2026-12-29T18:30:00Z')).map(({ date }) => date)).toEqual(dates.slice(1, 5))
  })

  it('ignores old tomorrow-based rows and keeps unavailable weather dated to the trip', () => {
    const trip = fixtureTrip()
    trip.requirements.start_date = '2026-12-16'
    trip.requirements.end_date = null
    const now = new Date('2026-12-02T06:00:00Z')
    const tripDay = { ...trip.weather[2], date: '2026-12-16' }
    trip.weather = ['2026-12-03', '2026-12-04', '2026-12-05'].map((date) => ({ ...trip.weather[0], date }))
    expect(upcomingWeather(trip, now)).toEqual([])
    trip.weather.push(tripDay)
    expect(upcomingWeather(trip, now)).toEqual([tripDay])
  })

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
    expect(hotelStayResults(trip).flatMap((stay) => stay.links.map((link) => link.provider))).toEqual(['Hotel Provider'])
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
