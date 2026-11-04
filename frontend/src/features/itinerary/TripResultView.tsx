import type { ReactNode } from 'react'
import type {
  BudgetCategory,
  ModeComparison,
  NoticeSeverity,
  PriceQuote,
  TransportOption,
  TravelMode,
  TripResponse,
} from '../../types/trip.ts'
import {
  formatDate,
  formatDurationRange,
  formatIndiaTime,
  formatMoney,
  formatPrice,
  priceStatusLabel,
  priceTypeLabel,
  resolvePriceStatus,
} from '../../utils/formatters.ts'
import { labelsFor } from '../../utils/labels.ts'
import { safeHttpsUrl } from '../../utils/linkSafety.ts'
import {
  attractionDisplay,
  groupNotices,
  NOTICE_SEVERITIES,
  safeBookingGroups,
  tripLanguage,
  tripType,
} from '../../utils/tripResult.ts'

const MODES: TravelMode[] = ['road', 'train', 'bus', 'flight']

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-white p-4 sm:p-5">
      <h3 className="font-display text-xl font-bold text-ink-soft">{title}</h3>
      <div className="mt-3">{children}</div>
    </section>
  )
}

function ExternalLink({ href, children }: { href: string | null | undefined; children: ReactNode }) {
  const safe = safeHttpsUrl(href)
  if (!safe) return null
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer" className="font-medium text-teal underline-offset-2 hover:underline">
      {children}
    </a>
  )
}

function StatusBadge({ quote }: { quote: Pick<PriceQuote, 'price_type' | 'source'> & Partial<PriceQuote> }) {
  const status = resolvePriceStatus(quote.status, quote.price_type, quote.source)
  const classes = status === 'live_search_result'
    ? 'bg-mint text-teal-deep'
    : status === 'unavailable'
      ? 'bg-red-50 text-red-800'
      : 'bg-amber/20 text-ink-soft'
  return <span className={`rounded-full px-3 py-1 text-sm font-semibold ${classes}`}>{priceStatusLabel(status)}</span>
}

function Price({ quote, unavailable }: { quote: PriceQuote; unavailable: string }) {
  return (
    <span>
      {formatPrice(quote, unavailable)}{' '}
      <StatusBadge quote={quote} />
      {quote.price_unit && <span className="font-mono text-xs text-muted"> · {quote.price_unit}</span>}
      {quote.note && <span className="mt-1 block text-xs text-muted">{quote.note}</span>}
    </span>
  )
}

function comparisonNotes(comparison: ModeComparison): string[] {
  return [...new Set([
    comparison.transport_price.note,
    comparison.total_price.note,
    ...comparison.notes,
  ].filter((item): item is string => Boolean(item)))]
}

function ModeComparisons({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const byMode = new Map((trip.mode_comparison ?? []).map((item) => [item.mode, item]))
  return (
    <Section title={labels.modeComparison}>
      <div className="grid gap-3 sm:grid-cols-2">
        {MODES.map((mode) => {
          const comparison = byMode.get(mode)
          return (
            <article key={mode} className="rounded-xl bg-paper p-3 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="font-semibold capitalize">{mode}</p>
                {comparison?.recommended && <span className="rounded-full px-3 py-1 text-sm font-semibold bg-mint text-teal-deep">{labels.recommended}</span>}
              </div>
              {comparison ? (
                <div className="mt-2 space-y-2">
                  <p><span className="text-muted">{labels.duration}:</span> {formatDurationRange(comparison.duration_minutes_min, comparison.duration_minutes_max)}</p>
                  <p><span className="text-muted">{labels.totalPrice}:</span> <Price quote={comparison.total_price} unavailable={labels.unavailable} /></p>
                  <p className="text-muted">{comparison.meets_deadline_estimate === true ? labels.meetsDeadline : comparison.meets_deadline_estimate === false ? labels.missesDeadline : labels.deadlineNotChecked}</p>
                  {comparisonNotes(comparison).map((note) => <p key={note} className="text-xs text-muted">{note}</p>)}
                </div>
              ) : (
                <div className="mt-2 space-y-2">
                  <p className="text-muted">{labels.duration}: {labels.notProvided}</p>
                  <p>{labels.price}: {labels.unavailable}</p>
                </div>
              )}
            </article>
          )
        })}
      </div>
    </Section>
  )
}

function NoticeGroup({ title, items, severity }: { title: string; items: string[]; severity: NoticeSeverity }) {
  if (items.length === 0) return null
  const classes = severity === 'blocking'
    ? 'rounded-xl bg-red-50 px-4 py-3 text-sm text-red-800'
    : severity === 'assumption'
      ? 'rounded-xl bg-amber/20 px-3 py-2 text-sm text-ink-soft'
      : severity === 'alternative'
        ? 'rounded-xl bg-mint px-4 py-2 text-sm text-teal-deep'
        : 'rounded-xl bg-paper p-3 text-sm'
  return (
    <div className={classes}>
      <h4 className="font-semibold">{title}</h4>
      <ul className="mt-1 list-disc space-y-1 pl-5">
        {items.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}
      </ul>
    </div>
  )
}

function Notices({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const groups = groupNotices(trip)
  const titles: Record<NoticeSeverity, string> = {
    blocking: labels.blocking,
    assumption: labels.assumptions,
    info: labels.info,
    alternative: labels.alternatives,
  }
  if (NOTICE_SEVERITIES.every((severity) => groups[severity].length === 0)) return null
  return (
    <Section title={labels.notices}>
      <div className="space-y-3">
        {NOTICE_SEVERITIES.map((severity) => (
          <NoticeGroup key={severity} severity={severity} title={titles[severity]} items={groups[severity].map((notice) => notice.message)} />
        ))}
      </div>
    </Section>
  )
}

function availabilityLabel(value: TransportOption['availability'], trip: TripResponse): string {
  const labels = labelsFor(tripLanguage(trip))
  if (value === 'listed_in_search' || value === 'available') return labels.listedInSearch
  if (value === 'unavailable') return labels.unavailable
  return labels.availabilityNotProvided
}

function transportGroups(trip: TripResponse) {
  const groups = new Map<string, { origin: string; destination: string; options: TransportOption[] }>()
  for (const leg of trip.route_legs) groups.set(`${leg.origin}\u0000${leg.destination}`, { origin: leg.origin, destination: leg.destination, options: [] })
  for (const option of trip.transport_options) {
    const key = `${option.origin}\u0000${option.destination}`
    const group = groups.get(key) ?? { origin: option.origin, destination: option.destination, options: [] }
    group.options.push(option)
    groups.set(key, group)
  }
  return [...groups.entries()].filter(([, group]) => group.options.length > 0)
}

function Budget({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const budget = trip.budget
  const combined = formatPrice({ amount: budget.total_estimated, amount_min: budget.estimated_total_min, amount_max: budget.estimated_total_max, currency: budget.currency }, labels.unavailable)
  const live = formatPrice({ amount: budget.live_based_total ?? null, amount_min: budget.live_based_total_min, amount_max: budget.live_based_total_max, currency: budget.currency }, labels.unavailable)
  const formula = formatPrice({ amount: null, amount_min: budget.estimate_based_total_min, amount_max: budget.estimate_based_total_max, currency: budget.currency }, labels.unavailable)
  const omitted = budget.omitted_categories ?? budget.unknown_categories
  return (
    <Section title={labels.budget}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-lg text-left text-sm">
          <thead><tr className="border-b border-line text-muted"><th className="py-2 pr-3">{labels.category}</th><th className="py-2 pr-3">{labels.amount}</th><th className="py-2 pr-3">{labels.status}</th><th className="py-2">{labels.source}</th></tr></thead>
          <tbody>
            {budget.categories.map((category: BudgetCategory) => (
              <tr key={category.name} className="border-b border-line/70">
                <td className="py-2 pr-3 font-medium">{category.name}</td>
                <td className="py-2 pr-3">{formatPrice({ ...category, currency: budget.currency }, labels.unavailable)}</td>
                <td className="py-2 pr-3"><StatusBadge quote={{ ...category, currency: budget.currency }} /></td>
                <td className="py-2 text-muted">{category.provider ?? category.source}{category.note && <span className="mt-1 block text-xs text-muted">{category.note}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {budget.categories.length === 0 && <p className="text-sm text-muted">{labels.noBudgetCategories}</p>}
      <dl className="mt-4 grid gap-3 rounded-xl bg-paper p-3 text-sm sm:grid-cols-3">
        <div><dt className="text-muted">{labels.knownSubtotal}</dt><dd className="font-semibold">{formatMoney(budget.known_subtotal, budget.currency)}</dd></div>
        <div><dt className="text-muted">{labels.yourBudget}</dt><dd className="font-semibold">{trip.requirements.budget == null ? labels.notProvided : formatMoney(trip.requirements.budget, budget.currency)}</dd></div>
        <div><dt className="text-muted">{labels.combinedRange}</dt><dd className="font-semibold">{combined}</dd></div>
        <div><dt className="text-muted">{labels.liveBasedPart}</dt><dd className="font-semibold">{live}</dd></div>
        <div><dt className="text-muted">{labels.formulaBasedPart}</dt><dd className="font-semibold">{formula}</dd></div>
      </dl>
      {budget.mixed_confidence && <p className="mt-2 text-sm text-muted">{labels.mixedConfidence}</p>}
      <p className="mt-2 text-sm text-muted">{labels.omittedCategories}: {omitted.length ? omitted.join(', ') : labels.notProvided}</p>
    </Section>
  )
}

function FollowUps({ trip, onFill }: { trip: TripResponse; onFill?: (text: string) => void }) {
  const labels = labelsFor(tripLanguage(trip))
  const followups = trip.suggested_followups ?? []
  if (!followups.length || !onFill) return null
  return (
    <Section title={labels.followUps}>
      <p className="text-sm text-muted">{labels.fillComposerHint}</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {followups.map((followup) => (
          <button key={followup} type="button" onClick={() => onFill(followup)} className="rounded-xl border border-line bg-paper px-4 py-3.5 text-left text-sm font-medium text-ink-soft transition-colors hover:border-teal">
            {followup}
          </button>
        ))}
      </div>
    </Section>
  )
}

export function TripResultView({ trip, onFillFollowup }: { trip: TripResponse; onFillFollowup?: (text: string) => void }) {
  const labels = labelsFor(tripLanguage(trip))
  const type = tripType(trip)
  const attractions = attractionDisplay(trip)
  const bookingGroups = safeBookingGroups(trip)
  const destinationTips = trip.destination_tips ?? []
  const feasibility = trip.feasible === true ? labels.feasible : trip.feasible === false ? labels.notFeasible : labels.notVerified

  return (
    <div className="mt-3 space-y-4" aria-label={labels.tripResult}>
      <Section title={labels.tripSummary}>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${trip.feasible === true ? 'bg-mint text-teal-deep' : trip.feasible === false ? 'bg-red-50 text-red-800' : 'bg-amber/20 text-ink-soft'}`}>{feasibility}</span>
          <span className="font-mono text-xs text-muted">{type === 'round_trip' ? labels.roundTrip : labels.oneWay} · {trip.status}</span>
        </div>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          <div><dt className="text-muted">{labels.origin}</dt><dd className="font-medium">{trip.requirements.origin ?? labels.notProvided}</dd></div>
          <div><dt className="text-muted">{labels.destinations}</dt><dd className="font-medium">{trip.requirements.destinations.length ? trip.requirements.destinations.join(', ') : labels.notProvided}</dd></div>
          <div><dt className="text-muted">{labels.startDate}</dt><dd className="font-medium">{trip.requirements.start_date ? formatDate(trip.requirements.start_date) : labels.notProvided}</dd></div>
          <div><dt className="text-muted">{labels.endDate}</dt><dd className="font-medium">{trip.requirements.end_date ? formatDate(trip.requirements.end_date) : labels.notProvided}</dd></div>
          <div><dt className="text-muted">{labels.travellers}</dt><dd className="font-medium">{trip.requirements.travelers}</dd></div>
          <div><dt className="text-muted">{labels.budget}</dt><dd className="font-medium">{trip.requirements.budget == null ? labels.notProvided : formatMoney(trip.requirements.budget)}</dd></div>
          <div><dt className="text-muted">{labels.returnDeadline}</dt><dd className="font-medium">{trip.requirements.return_deadline ? formatIndiaTime(trip.requirements.return_deadline) : labels.notProvided}</dd></div>
        </dl>
      </Section>

      <ModeComparisons trip={trip} />
      <Notices trip={trip} />
      <FollowUps trip={trip} onFill={onFillFollowup} />

      <Section title={labels.routeLegs}>
        {trip.route_legs.length === 0 ? <p className="text-sm text-muted">{labels.noRouteLegs}</p> : (
          <ol className="space-y-3">
            {trip.route_legs.map((leg, index) => (
              <li key={`${index}-${leg.origin}-${leg.destination}`} className="rounded-xl bg-paper p-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2"><p className="font-semibold">{index + 1}. {leg.origin} {labels.to} {leg.destination}</p><span className="font-mono text-xs uppercase text-muted">{leg.mode}</span></div>
                <div className="mt-2 grid gap-1 text-sm text-muted sm:grid-cols-2">
                  <p>{formatDurationRange(leg.duration_minutes_min, leg.duration_minutes_max, leg.duration_minutes)}{leg.duration_source ? ` · ${leg.duration_source}` : ''}</p>
                  <p>{leg.distance_km === null ? labels.distanceNotProvided : `${leg.distance_km} km`}</p>
                  <p>{labels.depart}: {leg.departure_at ? formatIndiaTime(leg.departure_at) : labels.notProvided}</p>
                  <p>{labels.arrive}: {leg.arrival_at ? formatIndiaTime(leg.arrival_at) : labels.notProvided}</p>
                  <p>{labels.overnightStops}: {leg.overnight_stops}</p>
                  <p>{labels.price}: <Price quote={leg.price} unavailable={labels.unavailable} /></p>
                </div>
                {leg.driving_segments.length > 0 && <ul className="mt-2 space-y-1 border-t border-line pt-2 text-xs text-muted">{leg.driving_segments.map((segment, segmentIndex) => <li key={`${segment.starts_at}-${segmentIndex}`}>{labels.drivingSegment} {segmentIndex + 1}: {formatIndiaTime(segment.starts_at)} {labels.to} {formatIndiaTime(segment.ends_at)}</li>)}</ul>}
              </li>
            ))}
          </ol>
        )}
      </Section>

      <Section title={labels.transportOptions}>
        {transportGroups(trip).length === 0 ? <p className="text-sm text-muted">{labels.noTransportOptions}</p> : (
          <div className="space-y-4">
            {transportGroups(trip).map(([key, group], groupIndex) => (
              <div key={key}>
                <h4 className="font-semibold">{labels.leg} {groupIndex + 1}: {group.origin} {labels.to} {group.destination}</h4>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  {group.options.map((option, index) => (
                    <article key={`${option.mode}-${option.provider}-${index}`} className="rounded-xl bg-paper p-3 text-sm">
                      <p className="font-semibold capitalize">{option.mode}</p>
                      <p className="mt-1 text-muted">{option.provider} · {availabilityLabel(option.availability, trip)}</p>
                      <p className="mt-1">{formatDurationRange(option.duration_minutes_min, option.duration_minutes_max, option.duration_minutes)} · <Price quote={option.price} unavailable={labels.unavailable} /></p>
                      {option.time_source === 'search_result' && (option.departure_at || option.arrival_at) && <p className="mt-2 text-xs text-muted">{labels.fromSearchResult}: {option.departure_at ? formatIndiaTime(option.departure_at) : labels.notProvided} {labels.to} {option.arrival_at ? formatIndiaTime(option.arrival_at) : labels.notProvided}</p>}
                      {option.mode === 'flight' && <p className="mt-1 text-xs text-muted">{labels.airline}: {option.airline ?? labels.notProvided} · {option.stops === 0 ? labels.direct : `${labels.stops}: ${option.stops ?? labels.notProvided}`}</p>}
                      {option.note && <p className="mt-1 text-xs text-muted">{option.note}</p>}
                    </article>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>

      <Section title={labels.dayWiseItinerary}>
        {trip.itinerary_days.length === 0 ? <p className="text-sm text-muted">{labels.noItinerary}</p> : <ol className="space-y-4">{trip.itinerary_days.map((day) => <li key={`${day.day}-${day.date}`}><h4 className="font-semibold">{labels.day} {day.day} · {formatDate(day.date)} · {day.destination}</h4>{day.activities.length === 0 ? <p className="mt-1 text-sm text-muted">{labels.noActivities}</p> : <ul className="mt-2 space-y-2 border-l-2 border-teal/30 pl-4">{day.activities.map((activity, index) => <li key={`${index}-${activity.title}`} className="text-sm"><p className="font-medium">{activity.title}</p><p className="text-muted">{activity.location}</p>{(activity.starts_at || activity.ends_at) && <p className="text-xs text-muted">{activity.starts_at ? formatIndiaTime(activity.starts_at) : labels.notProvided} {labels.to} {activity.ends_at ? formatIndiaTime(activity.ends_at) : labels.notProvided}</p>}{activity.notes && <p className="mt-1 text-muted">{activity.notes}</p>}</li>)}</ul>}</li>)}</ol>}
      </Section>

      <Budget trip={trip} />

      <Section title={labels.hotels}>
        {trip.hotels.length === 0 ? <p className="text-sm text-muted">{labels.noHotels}</p> : <div className="grid gap-3 sm:grid-cols-2">{trip.hotels.map((hotel, index) => <article key={`${index}-${hotel.name}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{hotel.name}</p><p className="text-muted">{hotel.destination} · {availabilityLabel(hotel.availability, trip)}</p><p className="mt-1">{formatDate(hotel.check_in)} {labels.to} {formatDate(hotel.check_out)}</p><p className="mt-1">{labels.nightly}: <Price quote={hotel.nightly_price} unavailable={labels.unavailable} /></p><p>{labels.stayTotal}: <Price quote={hotel.total_price} unavailable={labels.unavailable} /></p>{hotel.note && <p className="mt-1 text-xs text-muted">{hotel.note}</p>}</article>)}</div>}
      </Section>

      <Section title={labels.attractions}>
        {attractions.attractions.length === 0 && attractions.fallbacks.length === 0 && <p className="text-sm text-muted">{labels.noAttractions}</p>}
        <ul className="space-y-3">
          {attractions.attractions.map((attraction) => <li key={`${attraction.destination}-${attraction.name}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{attraction.name}</p><p className="text-xs text-muted">{attraction.destination}{attraction.category ? ` · ${attraction.category}` : ''}</p><p className="mt-1 text-muted">{attraction.description}</p>{(attraction.entry_fee.amount != null || (attraction.entry_fee.amount_min != null && attraction.entry_fee.amount_max != null)) && <p className="mt-1">{labels.entryFee}: <Price quote={attraction.entry_fee} unavailable={labels.unavailable} /></p>}<div className="mt-2 flex flex-wrap gap-3"><ExternalLink href={attraction.source_url}>{labels.primarySource}</ExternalLink>{attraction.additional_source_urls.map((url, sourceIndex) => <ExternalLink key={url} href={url}>{labels.additionalSource} {sourceIndex + 1}</ExternalLink>)}</div></li>)}
          {attractions.fallbacks.map((fallback) => <li key={fallback.destination} className="rounded-xl bg-paper p-3 text-sm text-muted">{labels.attractionUnavailablePrefix} {fallback.destination} {labels.attractionUnavailableSuffix}{fallback.reasonText ? ` (${fallback.reasonText})` : fallback.reason ? ` (${labels.sourceReason[fallback.reason]})` : ''}.</li>)}
        </ul>
      </Section>

      <Section title={labels.destinationTips}>
        <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-muted">{labels.curated}</p>
        {destinationTips.length === 0 ? <p className="text-sm text-muted">{labels.noTips}</p> : <ul className="space-y-3">{destinationTips.map((tip) => <li key={`${tip.title}-${tip.source_url}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{tip.title}</p><p className="mt-1 text-muted">{tip.snippet}</p><p className="mt-2 text-xs text-muted">{labels.updated} {formatDate(tip.updated_at)} · <ExternalLink href={tip.source_url}>{labels.source}</ExternalLink></p></li>)}</ul>}
      </Section>

      <Section title={labels.dataSources}>
        {trip.data_sources.length === 0 ? <p className="text-sm text-muted">{labels.noDataSources}</p> : <ul className="divide-y divide-line text-sm">{trip.data_sources.map((source, index) => <li key={`${index}-${source.name}`} className="flex flex-wrap items-center justify-between gap-2 py-2"><span className="font-medium">{source.name}</span><span className="text-muted">{source.status} · {priceTypeLabel(source.price_type)} · {labels.fetched} {formatIndiaTime(source.fetched_at)}{source.updated_at ? ` · ${labels.updated} ${formatDate(source.updated_at)}` : ''}{source.reason_text ? ` · ${source.reason_text}` : source.reason ? ` · ${labels.sourceReason[source.reason]}` : ''}</span></li>)}</ul>}
      </Section>

      <Section title={labels.bookingLinks}>
        <p className="rounded-xl bg-amber/20 px-3 py-2 text-sm font-medium text-ink-soft">{labels.bookingNotice}</p>
        {bookingGroups.length === 0 ? <p className="mt-3 text-sm text-muted">{labels.noBookingLinks}</p> : <div className="mt-3 space-y-4">{bookingGroups.map((group, groupIndex) => {
          const title = group.kind === 'leg' ? `${labels.leg} ${(group.index ?? groupIndex) + 1}: ${group.origin ?? labels.notProvided} ${labels.to} ${group.destination ?? labels.notProvided}` : group.kind === 'stay' ? `${labels.stay} ${group.index == null ? groupIndex + 1 : group.index + 1}: ${group.destination ?? labels.notProvided}` : labels.otherProviderSearches
          return <div key={group.key}><h4 className="font-semibold">{title}</h4><ul className="mt-1 space-y-2 text-sm">{group.links.map((link) => <li key={`${link.provider}-${link.mode}-${link.url}`} className="rounded-xl bg-paper p-3"><ExternalLink href={link.url}>{link.label}</ExternalLink><p className="mt-1 text-xs text-muted">{link.provider} · {link.mode} · {formatDate(link.date)}{link.check_in ? ` · ${labels.checkIn} ${formatDate(link.check_in)}` : ''}{link.check_out ? ` · ${labels.checkOut} ${formatDate(link.check_out)}` : ''}</p><p className="mt-1 text-xs text-muted">{link.note}</p></li>)}</ul></div>
        })}</div>}
      </Section>
    </div>
  )
}
