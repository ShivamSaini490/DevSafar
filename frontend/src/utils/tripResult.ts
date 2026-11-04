import type {
  AttractionOption,
  BookingLink,
  DataSourceReason,
  Language,
  Notice,
  NoticeSeverity,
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

export function tripLanguage(trip: TripResponse): Language {
  return trip.language ?? trip.requirements.language ?? 'en'
}

export function tripType(trip: TripResponse): TripType {
  if (trip.trip_type) return trip.trip_type
  if (trip.requirements.trip_type) return trip.requirements.trip_type
  return trip.requirements.return_to_origin === true ? 'round_trip' : 'one_way'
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
  if (link.mode === 'hotel' || link.stay_index !== null) {
    const stay = link.stay_index === null ? undefined : trip.hotels[link.stay_index]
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
  if (link.leg_index !== null) {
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
