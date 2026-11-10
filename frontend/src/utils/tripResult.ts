import type {
  AttractionOption,
  BookingLink,
  BudgetCategory,
  DataSourceReason,
  Language,
  Notice,
  NoticeSeverity,
  RouteLeg,
  TransportMode,
  TransportOption,
  TripResponse,
  TripType,
} from '../types/trip.ts'
import { safeHttpsUrl } from './linkSafety.ts'

export const NOTICE_SEVERITIES: NoticeSeverity[] = [
  'blocking',
  'assumption',
  'info',
  'alternative',
]

const TRANSPORT_MODE_ORDER = ['flight', 'train', 'bus', 'road'] as const

function transportModeRank(mode: TransportOption['mode']): number {
  const rank = TRANSPORT_MODE_ORDER.findIndex((item) => item === mode)
  return rank === -1 ? TRANSPORT_MODE_ORDER.length : rank
}

export interface TransportGroup {
  key: string
  origin: string
  destination: string
  options: TransportOption[]
  fallbackLegs: RouteLeg[]
}

/** Keeps each route together and gives every route the same predictable mode order. */
export function orderedTransportGroups(trip: TripResponse): TransportGroup[] {
  const groups = new Map<string, TransportGroup>()
  for (const leg of trip.route_legs ?? []) {
    const key = `${leg.origin}\u0000${leg.destination}`
    const group = groups.get(key) ?? { key, origin: leg.origin, destination: leg.destination, options: [], fallbackLegs: [] }
    group.fallbackLegs.push(leg)
    groups.set(key, group)
  }
  for (const option of trip.transport_options ?? []) {
    const key = `${option.origin}\u0000${option.destination}`
    const group = groups.get(key) ?? { key, origin: option.origin, destination: option.destination, options: [], fallbackLegs: [] }
    group.options.push(option)
    groups.set(key, group)
  }
  return [...groups.values()]
    .filter((group) => group.options.length > 0)
    .map((group) => ({
      ...group,
      options: [...group.options].sort((left, right) => (
        transportModeRank(left.mode) - transportModeRank(right.mode)
      )),
      fallbackLegs: group.fallbackLegs
        .filter((leg) => !group.options.some((option) => option.mode === leg.mode))
        .sort((left, right) => transportModeRank(left.mode) - transportModeRank(right.mode)),
    }))
}

/** Transport and hotel already have detailed cards; repeating them in costs is misleading. */
export function supplementalBudgetCategories(categories: BudgetCategory[]): BudgetCategory[] {
  return categories.filter((category) => {
    const name = category.name.trim().toLocaleLowerCase()
    return !name.includes('transport') && !name.includes('hotel') && !name.includes('stay')
  })
}

export function tripLanguage(trip: TripResponse): Language {
  return trip.language ?? trip.requirements?.language ?? 'en'
}

export function tripType(trip: TripResponse): TripType {
  if (trip.trip_type) return trip.trip_type
  if (trip.requirements?.trip_type) return trip.requirements.trip_type
  return trip.requirements?.return_to_origin === true ? 'round_trip' : 'one_way'
}

export function groupNotices(trip: TripResponse): Record<NoticeSeverity, Notice[]> {
  const groups: Record<NoticeSeverity, Notice[]> = {
    blocking: [],
    assumption: [],
    info: [],
    alternative: [],
  }
  if (trip.notices?.length) {
    for (const notice of trip.notices) groups[notice.severity].push(notice)
    return groups
  }
  for (const warning of trip.warnings ?? []) {
    groups.info.push({
      code: 'unknown_prices',
      severity: 'info',
      message: warning,
    })
  }
  return groups
}

export interface BookingGroup {
  key: string
  kind: 'leg' | 'stay' | 'other'
  index: number | null
  origin: string | null
  destination: string | null
  checkIn: string | null
  checkOut: string | null
  links: BookingLink[]
}

function bookingGroupIdentity(trip: TripResponse, link: BookingLink): Omit<BookingGroup, 'links'> {
  if (link.mode === 'hotel' || link.stay_index != null) {
    const stay = link.stay_index == null ? undefined : trip.hotels?.[link.stay_index]
    const destination = stay?.destination ?? link.destination
    const checkIn = stay?.check_in ?? link.check_in ?? link.date
    const checkOut = stay?.check_out ?? link.check_out
    return {
      key: `stay:${destination}:${checkIn}:${checkOut ?? ''}`,
      kind: 'stay',
      index: link.stay_index,
      origin: null,
      destination,
      checkIn,
      checkOut,
    }
  }
  if (link.leg_index != null) {
    const leg = trip.route_legs[link.leg_index]
    return {
      key: `leg:${link.leg_index}`,
      kind: 'leg',
      index: link.leg_index,
      origin: leg?.origin ?? link.origin,
      destination: leg?.destination ?? link.destination,
      checkIn: null,
      checkOut: null,
    }
  }
  if (link.origin) {
    return {
      key: `leg:${link.origin}:${link.destination}:${link.date}`,
      kind: 'leg',
      index: null,
      origin: link.origin,
      destination: link.destination,
      checkIn: null,
      checkOut: null,
    }
  }
  return {
    key: 'other',
    kind: 'other',
    index: null,
    origin: null,
    destination: link.destination,
    checkIn: null,
    checkOut: null,
  }
}

export function safeBookingGroups(trip: TripResponse): BookingGroup[] {
  const groups = new Map<string, BookingGroup>()
  const seen = new Set<string>()
  for (const link of trip.booking_links ?? []) {
    const url = safeHttpsUrl(link.url)
    if (!url) continue
    const identity = bookingGroupIdentity(trip, link)
    const dedupeKey = `${identity.key}:${link.provider}:${link.mode}:${url}`
    if (seen.has(dedupeKey)) continue
    seen.add(dedupeKey)
    const group = groups.get(identity.key) ?? { ...identity, links: [] }
    group.links.push({ ...link, url })
    groups.set(identity.key, group)
  }
  return [...groups.values()]
}

function safeBookingLinks(trip: TripResponse): BookingLink[] {
  return safeBookingGroups(trip).flatMap((group) => group.links)
}

export function transportBookingLinks(
  trip: TripResponse,
  mode: TransportMode,
  origin: string,
  destination: string,
  travelDate: string | null,
): BookingLink[] {
  if (mode === 'unknown') return []
  return safeBookingLinks(trip).filter((link) => (
    link.mode === mode
    && link.origin === origin
    && link.destination === destination
    && (travelDate == null || link.date === travelDate)
  ))
}

export function hotelBookingLinks(trip: TripResponse, hotelIndex: number): BookingLink[] {
  const hotel = trip.hotels?.[hotelIndex]
  if (!hotel) return []
  return safeBookingLinks(trip).filter((link) => (
    link.mode === 'hotel'
    && (
      link.stay_index === hotelIndex
      || (
        link.stay_index == null
        && link.destination === hotel.destination
        && (link.check_in ?? link.date) === hotel.check_in
        && link.check_out === hotel.check_out
      )
    )
  ))
}

export function isStubAttraction(attraction: AttractionOption): boolean {
  return attraction.entry_fee.source === 'stub'
    || attraction.entry_fee.provider === 'stub'
    || attraction.name.toLocaleLowerCase().startsWith('stub attraction')
}

export interface AttractionFallback {
  destination: string
  reason?: DataSourceReason
  reasonText?: string | null
}

export function attractionDisplay(trip: TripResponse): {
  attractions: AttractionOption[]
  fallbacks: AttractionFallback[]
} {
  const attractions = (trip.attractions ?? []).filter((item) => !isStubAttraction(item))
  const stubDestinations = new Set(
    (trip.attractions ?? []).filter(isStubAttraction).map((item) => item.destination),
  )
  const source = (trip.data_sources ?? []).find((item) =>
    item.name.toLocaleLowerCase().includes('tavily')
    || item.name.toLocaleLowerCase().includes('places'),
  )
  if (attractions.length === 0 && source?.status === 'degraded') {
    for (const destination of trip.requirements.destinations ?? []) stubDestinations.add(destination)
  }
  const visibleDestinations = new Set(attractions.map((item) => item.destination))
  const fallbacks = [...stubDestinations]
    .filter((destination) => !visibleDestinations.has(destination))
    .map((destination) => ({
      destination,
      reason: source?.reason,
      reasonText: source?.reason_text,
    }))
  return { attractions, fallbacks }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Current API boundary guard. Display helpers separately retain legacy fallbacks. */
export function isTripResponse(value: unknown): value is TripResponse {
  if (!isRecord(value) || typeof value.trip_id !== 'string') return false
  if (!['needs_clarification', 'completed', 'failed'].includes(String(value.status))) return false
  if (!isRecord(value.requirements) || !Array.isArray(value.requirements.destinations)) return false
  if (!['one_way', 'round_trip'].includes(String(value.trip_type))) return false
  if (!['en', 'hinglish'].includes(String(value.language))) return false
  if (!isRecord(value.budget) || !Array.isArray(value.budget.categories)) return false
  const listFields = [
    'notices',
    'warnings',
    'assumptions',
    'suggested_followups',
    'route_legs',
    'transport_options',
    'hotels',
    'attractions',
    'itinerary_days',
    'data_sources',
    'destination_tips',
    'booking_links',
    'mode_comparison',
    'weather',
  ]
  return listFields.every((field) => Array.isArray(value[field]))
}
