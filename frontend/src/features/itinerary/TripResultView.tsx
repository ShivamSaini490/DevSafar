import type { ReactNode } from 'react'
import { BusFront, CarFront, MapPinned, Plane, TrainFront } from 'lucide-react'
import type {
  BookingLink,
  BudgetCategory,
  ConnectionAlternative,
  NoticeSeverity,
  PriceQuote,
  RouteLeg,
  TransportOption,
  TripResponse,
} from '../../types/trip.ts'
import {
  formatDate,
  formatDurationRange,
  formatIndiaTime,
  formatMoney,
  formatPrice,
  formatWeatherRain,
  formatWeatherTemperature,
  priceStatusLabel,
  resolvePriceStatus,
} from '../../utils/formatters.ts'
import { labelsFor } from '../../utils/labels.ts'
import { safeHttpsUrl } from '../../utils/linkSafety.ts'
import {
  attractionDisplay,
  drivingDirectionsUrl,
  groupNotices,
  hotelStayResults,
  NOTICE_SEVERITIES,
  orderedTransportGroups,
  supplementalBudgetCategories,
  transportBookingLinks,
  tripLanguage,
  tripType,
  tripVerificationLabel,
  upcomingWeather,
} from '../../utils/tripResult.ts'

const DISPLAY_MODES = ['flight', 'train', 'bus', 'road'] as const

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

function StatusBadge({ quote }: { quote: Pick<PriceQuote, 'price_type' | 'source'> & { status?: PriceQuote['status'] } }) {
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

function PlainPrice({ quote, unavailable }: { quote: PriceQuote; unavailable: string }) {
  return <>{formatPrice(quote, unavailable)}</>
}

function providerInitials(provider: string): string {
  const words = provider.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return '↗'
  return words.slice(0, 2).map((word) => word[0]).join('').toLocaleUpperCase()
}

function providerFavicon(url: string): string | null {
  try {
    return new URL('/favicon.ico', url).toString()
  } catch {
    return null
  }
}

function BookingButtons({ links, trip, useSearchLabels = false }: {
  links: BookingLink[]
  trip: TripResponse
  useSearchLabels?: boolean
}) {
  const labels = labelsFor(tripLanguage(trip))
  if (links.length === 0) return <span className="text-muted">{labels.unavailable}</span>
  const unique = [...new Map(links.map((link) => [link.url, link])).values()]
  return (
    <span className="flex flex-wrap gap-2">
      {unique.map((link) => {
        const safe = safeHttpsUrl(link.url)
        if (!safe) return null
        const favicon = providerFavicon(safe)
        return (
          <a
            key={`${link.provider}-${link.mode}-${safe}`}
            href={safe}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={useSearchLabels ? link.label : `${labels.bookNow}: ${link.provider}`}
            className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 font-medium text-teal hover:border-teal"
          >
            <span className="relative grid size-7 shrink-0 place-items-center overflow-hidden rounded-lg bg-mint text-xs font-bold text-teal-deep">
              {providerInitials(link.provider)}
              {favicon && <img src={favicon} alt="" loading="lazy" referrerPolicy="no-referrer" className="absolute inset-0 size-full bg-white object-contain" onError={(event) => { event.currentTarget.hidden = true }} />}
            </span>
            {link.provider}
          </a>
        )
      })}
    </span>
  )
}

function DrivingMapLink({ origin, destination, label }: { origin: string; destination: string; label: string }) {
  return (
    <a href={drivingDirectionsUrl(origin, destination)} target="_blank" rel="noopener noreferrer"
      className="mt-3 inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 font-medium text-teal hover:border-teal">
      <MapPinned className="size-5 shrink-0" aria-hidden="true" />
      <span>{label}<span className="block text-xs text-muted">{origin} → {destination}</span></span>
    </a>
  )
}

const transportIcons = { flight: Plane, train: TrainFront, bus: BusFront, road: CarFront }

export function FocusedTransportActions({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const modeNames = { flight: 'Flight', train: 'Train', bus: 'Bus', road: labels.byRoad }
  const actions = trip.route_legs.flatMap((leg) => {
    if (leg.mode === 'unknown') return []
    const links = transportBookingLinks(trip, leg.mode, leg.origin, leg.destination, leg.travel_date ?? null)
    if (!links.length && leg.mode !== 'road') return []
    return [{ leg, links, Icon: transportIcons[leg.mode], label: modeNames[leg.mode] }]
  })
  if (!actions.length) return null

  return (
    <section aria-label={labels.transportOptions} className="space-y-3 rounded-xl border border-line bg-white p-3 text-sm">
      {actions.map(({ leg, links, Icon, label }) => (
        <div key={JSON.stringify([leg.mode, leg.origin, leg.destination, leg.travel_date])}>
          <p className="flex flex-wrap items-center gap-2 font-semibold">
            <Icon className="size-4 text-teal" aria-hidden="true" />
            <span>{label} · {leg.origin} → {leg.destination}{leg.travel_date && ` · ${formatDate(leg.travel_date)}`}</span>
          </p>
          {links.length > 0 && <div className="mt-2"><BookingButtons links={links} trip={trip} useSearchLabels /></div>}
          {leg.mode === 'road' && <DrivingMapLink origin={leg.origin} destination={leg.destination} label={labels.openDrivingMap} />}
        </div>
      ))}
    </section>
  )
}

function BudgetComparisonSection({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const { origin, destinations, start_date, end_date, travelers, budget } = trip.requirements
  const modeLabels = { flight: 'Flight', train: 'Train', bus: 'Bus', road: labels.byRoad }
  const hasComparison = trip.mode_comparison.some((row) => row.budget_fit)
  return (
    <Section title={labels.budgetComparison}>
      <p className="font-semibold">{labels.yourBudget}: {formatMoney(budget)}</p>
      <p className="mt-1 text-sm text-muted">
        {[origin, ...destinations].filter(Boolean).join(' → ')} · {tripType(trip) === 'round_trip' ? labels.roundTrip : labels.oneWay} · {labels.travellers}: {travelers}
        {start_date && ` · ${formatDate(start_date)}`}
        {start_date && end_date && end_date !== start_date && ` – ${formatDate(end_date)}`}
      </p>
      {!hasComparison && <p className="mt-3 text-sm text-muted">{labels.budgetResultsUnavailable}</p>}
      <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {trip.mode_comparison.map((row) => {
          const fit = row.budget_fit
          if (!fit) return null
          const quote = row.transport_price
          const fare = quote.amount_min != null && quote.amount_max != null ? { ...quote, amount: null } : quote
          return (
            <li key={row.mode} className="rounded-xl bg-paper p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-1">
                <h4 className="font-semibold">{modeLabels[row.mode]}</h4>
                {row.recommended && fit.trip === 'within_budget' && row.meets_deadline_estimate !== false && (
                  <span className="rounded-full bg-mint px-2 py-0.5 text-xs text-teal-deep">{labels.recommended}</span>
                )}
              </div>
              <dl className="mt-2 space-y-2">
                <div>
                  <dt className="text-muted">{labels.transportTotal} · {labels.budgetFit[fit.transport]}</dt>
                  <dd><Price quote={fare} unavailable={labels.budgetFit.unknown} /></dd>
                </div>
                <div>
                  <dt className="text-muted">{labels.estimatedTripTotal} · {labels.budgetFit[fit.trip]}</dt>
                  <dd><PlainPrice quote={row.total_price} unavailable={labels.budgetFit.unknown} /></dd>
                </div>
                {fit.remaining_after_transport_min != null && fit.remaining_after_transport_max != null && (
                  <div>
                    <dt className="text-muted">{labels.leftAfterTransport}</dt>
                    <dd>{formatPrice({ amount: null, amount_min: fit.remaining_after_transport_min, amount_max: fit.remaining_after_transport_max })}</dd>
                  </div>
                )}
              </dl>
              {quote.price_type !== 'unknown' && (
                <p className="mt-2 text-xs text-muted">{labels.source}: {quote.provider || quote.source} · {labels.observed} {formatIndiaTime(quote.observed_at ?? quote.fetched_at)}</p>
              )}
              {row.mode === 'train' && quote.price_type === 'estimate' && <p className="mt-2 text-xs text-muted">{labels.trainFareCaveat}</p>}
              {row.meets_deadline_estimate === false && <p className="mt-2 text-xs font-semibold">{labels.missesDeadline}</p>}
            </li>
          )
        })}
      </ul>
      {hasComparison && <p className="mt-3 text-xs text-muted">{labels.budgetCostScope}</p>}
    </Section>
  )
}

function TransportModesSection({ trip }: { trip: TripResponse }) {
  const groups = orderedTransportGroups(trip)
  const labels = labelsFor(tripLanguage(trip))
  const hindi = tripLanguage(trip) === 'hinglish'
  const focus = trip.response_focus
  const budgetFollowup = focus?.kind === 'budget'
  const budgetRows = trip.mode_comparison.filter((row) => row.budget_fit)
  const budgetModes = budgetRows.filter((row) =>
    (row.budget_fit?.trip === 'within_budget' || row.budget_fit?.trip === 'possibly_within_budget')
      && row.meets_deadline_estimate !== false
      && (!trip.requirements.preferred_modes?.length || trip.requirements.preferred_modes.includes(row.mode)),
  ).map((row) => row.mode)
  const modes = focus
    ? DISPLAY_MODES.filter((mode) => focus.modes.includes(mode))
    : budgetRows.length ? DISPLAY_MODES.filter((mode) => budgetModes.includes(mode)) : DISPLAY_MODES
  if (!modes.length) return null
  const modeLabels = { flight: 'Flight', train: 'Train', bus: 'Bus', road: labels.byRoad }
  const renderAlternative = (option: ConnectionAlternative) => {
    const fallbackShown = option.segments.some((segment) =>
      segment.mode === 'road' && segment.origin === option.road_fallback.origin
      && segment.destination === option.road_fallback.destination,
    )
    return (
      <article key={option.hub_code} className="rounded-xl bg-paper p-3 text-sm">
        <p className="font-semibold">{option.hub_name} ({option.hub_code})</p>
        <p className="text-muted">{option.distance_to_destination_km} km {hindi ? 'destination se (seedhi doori)' : 'from destination (straight line)'}</p>
        <ol className="mt-2 space-y-2">
          {option.segments.map((segment, index) => (
              <li key={index}>
                <p><span className="font-semibold capitalize">{segment.mode}</span> · {segment.origin}{segment.origin_hub_code && ` (${segment.origin_hub_code})`} → {segment.destination}{segment.destination_hub_code && ` (${segment.destination_hub_code})`}</p>
                {segment.mode === 'road' ? (
                  <DrivingMapLink origin={segment.origin} destination={segment.destination} label={labels.openDrivingMap} />
                ) : (
                  <>
                    {(segment.train_name || segment.airline) && <p className="text-muted">{segment.train_name || segment.airline}{segment.train_number && ` (${segment.train_number})`}</p>}
                    <p className="text-muted">
                      {segment.time_source === 'search_result' || segment.availability === 'listed_in_search'
                        ? labels.listedInSearch
                        : segment.availability === 'unavailable'
                          ? labels.unavailable
                          : hindi ? 'Service verify karein' : 'Check service availability'}
                    </p>
                    {segment.departure_at && <p className="text-muted">{formatIndiaTime(segment.departure_at)}{segment.arrival_at && ` → ${formatIndiaTime(segment.arrival_at)}`}</p>}
                    {segment.price.price_type !== 'unknown' && (
                      <p><Price quote={segment.price} unavailable={labels.unavailable} /> · {segment.price.provider}</p>
                    )}
                  </>
                )}
              </li>
          ))}
        </ol>
        {!fallbackShown && <DrivingMapLink origin={option.road_fallback.origin} destination={option.road_fallback.destination} label={hindi ? 'Road transfer ka backup' : 'Road transfer alternative'} />}
      </article>
    )
  }
  return (
    <Section title={labels.transportOptions}>
      {!groups.length && <p className="text-sm text-muted">{labels.noTransportOptions}</p>}
      {groups.map((group, index) => {
        const route = trip.connecting_routes?.find((item) =>
          item.origin === group.origin && item.destination === group.destination,
        )
        return (
          <div key={group.key} className="mt-3 space-y-3">
            <h4 className="font-semibold">{labels.leg} {index + 1}: {group.origin} → {group.destination}</h4>
            {modes.map((mode) => {
              const hideUnpricedConnections = budgetFollowup || (!focus && budgetRows.length > 0)
              const alternatives = hideUnpricedConnections ? [] : mode === 'flight' ? route?.flights ?? [] : mode === 'train' ? route?.trains ?? [] : []
              const localHub = mode === 'flight' ? route?.local_airport_code : mode === 'train' ? route?.local_station_code : null
              const direct: (TransportOption | RouteLeg)[] = [
                ...group.options.filter((option) => option.mode === mode),
                ...group.fallbackLegs.filter((leg) => leg.mode === mode),
              ]
              const directRows = alternatives.length && !localHub ? [] : direct
              const links = transportBookingLinks(trip, mode, group.origin, group.destination, null)
              const requested = trip.requirements.preferred_modes?.includes(mode)
              const recommended = trip.mode_comparison.some((comparison) => comparison.mode === mode && comparison.recommended
                && (!comparison.budget_fit || comparison.budget_fit.trip === 'within_budget'))
              return (
                <section key={mode} aria-label={modeLabels[mode]}>
                  <div className="flex flex-wrap items-center gap-2">
                    <h5 className="font-semibold">{modeLabels[mode]}</h5>
                    {(requested || recommended) && <span className="rounded-full bg-mint px-2 py-0.5 text-xs text-teal-deep">
                      {requested ? (hindi ? 'Aapki choice' : 'Your choice') : labels.recommended}
                    </span>}
                  </div>
                  {localHub && <p className="text-sm text-muted">{mode === 'train' ? 'Local station' : 'Local airport'}: {localHub}</p>}
                  {!directRows.length && !alternatives.length && (
                    <p className="mt-1 text-sm text-muted">{hindi ? 'Route details verify nahi ho paaye.' : 'Route details could not be verified.'}</p>
                  )}
                  {(directRows.length > 0 || alternatives.length > 0) && (
                    <div className="mt-2 grid gap-3 sm:grid-cols-2">
                      {directRows.map((option, optionIndex) => {
                        const matchingLeg = trip.route_legs.find((leg) => leg.mode === mode && leg.origin === option.origin && leg.destination === option.destination)
                        const distance = option.distance_km ?? matchingLeg?.distance_km
                        return (
                          <article key={optionIndex} className="rounded-xl bg-paper p-3 text-sm">
                            {'availability' in option && option.availability === 'unavailable' && (
                              <p className="font-semibold">{hindi ? 'Direct service ki details available nahi hain' : 'Direct service details unavailable'}</p>
                            )}
                            {'train_number' in option && option.train_number && (
                              <p className="font-semibold">{option.train_name ?? 'Train'} ({option.train_number})</p>
                            )}
                            {option.time_source === 'search_result' && option.departure_at && (
                              <p className="text-muted">{formatIndiaTime(option.departure_at)}{option.arrival_at && ` → ${formatIndiaTime(option.arrival_at)}`}</p>
                            )}
                            <p className="mt-1"><span className="text-muted">{labels.duration}:</span> {formatDurationRange(option.duration_minutes_min, option.duration_minutes_max, option.duration_minutes)}</p>
                            <p className="mt-1"><span className="text-muted">{labels.distance}:</span> {distance == null ? labels.notProvided : `${distance} km`}</p>
                            <p className="mt-1"><span className="text-muted">{labels.price}:</span> {budgetRows.length ? <Price quote={option.price} unavailable={labels.unavailable} /> : <PlainPrice quote={option.price} unavailable={labels.unavailable} />}</p>
                          </article>
                        )
                      })}
                      {alternatives.map(renderAlternative)}
                    </div>
                  )}
                  {alternatives.length > 0 && <p className="mt-1 text-xs text-muted">{hindi ? 'Booking se pehle availability aur transfer time check karein.' : 'Check availability and allow time for each transfer before booking.'}</p>}
                  {mode === 'road'
                    ? <DrivingMapLink origin={group.origin} destination={group.destination} label={labels.openDrivingMap} />
                    : links.length > 0 && <div className="mt-3"><BookingButtons links={links} trip={trip} /></div>}
                </section>
              )
            })}
          </div>
        )
      })}
    </Section>
  )
}

function WeatherStatusBadge({ status, trip }: { status: 'live_search_result' | 'unavailable' | 'stale_snapshot'; trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const classes = status === 'live_search_result'
    ? 'bg-mint text-teal-deep'
    : status === 'unavailable'
      ? 'bg-red-50 text-red-800'
      : 'bg-amber/20 text-ink-soft'
  const text = status === 'live_search_result'
    ? labels.weatherLive
    : status === 'unavailable'
      ? labels.weatherUnavailable
      : labels.weatherStale
  return <span className={`rounded-full px-3 py-1 text-sm font-semibold ${classes}`}>{text}</span>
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

function DailyCosts({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const budget = trip.budget
  const categories = supplementalBudgetCategories(budget.categories)
  const food = categories.find((category) => category.name.trim().toLocaleLowerCase() === 'food')
  const hasDailyFood = food?.price_unit.toLocaleLowerCase().includes('day') === true
  return (
    <Section title={labels.dailyCosts}>
      {food && !hasDailyFood && <p className="mb-3 text-sm text-muted">{labels.foodPerDay}: {labels.notProvided}</p>}
      <div className="overflow-x-auto">
        <table className="w-full min-w-lg text-left text-sm">
          <thead><tr className="border-b border-line text-muted"><th className="py-2 pr-3">{labels.category}</th><th className="py-2 pr-3">{labels.amount}</th><th className="py-2 pr-3">{labels.status}</th><th className="py-2">{labels.source}</th></tr></thead>
          <tbody>
            {categories.map((category: BudgetCategory) => (
              <tr key={category.name} className="border-b border-line/70">
                <td className="py-2 pr-3 font-medium">{category.name.toLocaleLowerCase() === 'food' && !hasDailyFood ? labels.foodTotal : category.name}</td>
                <td className="py-2 pr-3">{formatPrice({ ...category, currency: budget.currency }, labels.unavailable)}</td>
                <td className="py-2 pr-3"><StatusBadge quote={{ price_type: category.price_type, source: category.source, status: category.status }} /></td>
                <td className="py-2 text-muted">{category.provider ?? category.source}{category.price_unit ? ` · ${category.price_unit}` : ''}{category.note && <span className="mt-1 block text-xs text-muted">{category.note}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {categories.length === 0 && <p className="text-sm text-muted">{labels.noBudgetCategories}</p>}
    </Section>
  )
}

function TripTotal({ trip }: { trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  const budget = trip.budget
  const combined = formatPrice({ amount: budget.total_estimated, amount_min: budget.estimated_total_min, amount_max: budget.estimated_total_max, currency: budget.currency }, labels.unavailable)
  const live = formatPrice({ amount: budget.live_based_total ?? null, amount_min: budget.live_based_total_min, amount_max: budget.live_based_total_max, currency: budget.currency }, labels.unavailable)
  const formula = formatPrice({ amount: null, amount_min: budget.estimate_based_total_min, amount_max: budget.estimate_based_total_max, currency: budget.currency }, labels.unavailable)
  const omitted = budget.omitted_categories ?? budget.unknown_categories
  return (
    <Section title={labels.totalTripCost}>
      <dl className="grid gap-3 rounded-xl bg-paper p-3 text-sm sm:grid-cols-3">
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
  if (trip.status === 'needs_clarification') {
    return <FollowUps trip={trip} onFill={onFillFollowup} />
  }
  if (trip.response_focus) {
    return (
      <div className="mt-3 space-y-4" aria-label={labels.tripResult}>
        {trip.response_focus.kind === 'budget' && <BudgetComparisonSection trip={trip} />}
        <TransportModesSection trip={trip} />
      </div>
    )
  }

  const type = tripType(trip)
  const attractions = attractionDisplay(trip)
  const destinationTips = trip.destination_tips ?? []
  const weather = upcomingWeather(trip)
  const hotels = hotelStayResults(trip)
  const feasibility = tripVerificationLabel(trip)
  const { start_date, end_date, return_deadline, budget } = trip.requirements

  return (
    <div className="mt-3 space-y-4" aria-label={labels.tripResult}>
      <Section title={labels.tripSummary}>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${trip.feasible === true ? 'bg-mint text-teal-deep' : trip.feasible === false ? 'bg-red-50 text-red-800' : 'bg-amber/20 text-ink-soft'}`}>{feasibility}</span>
          <span className="rounded-full px-3 py-1 text-sm font-semibold bg-mint text-teal-deep">{type === 'round_trip' ? labels.roundTrip : labels.oneWay}</span>
        </div>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          <div><dt className="text-muted">{labels.origin}</dt><dd className="font-medium">{trip.requirements.origin ?? labels.notProvided}</dd></div>
          <div><dt className="text-muted">{labels.destinations}</dt><dd className="font-medium">{trip.requirements.destinations.length ? trip.requirements.destinations.join(', ') : labels.notProvided}</dd></div>
          <div><dt className="text-muted">{labels.startDate}</dt><dd className="font-medium">{trip.requirements.start_date ? formatDate(trip.requirements.start_date) : labels.notProvided}</dd></div>
          {end_date && end_date !== start_date && <div><dt className="text-muted">{labels.endDate}</dt><dd className="font-medium">{formatDate(end_date)}</dd></div>}
          <div><dt className="text-muted">{labels.travellers}</dt><dd className="font-medium">{trip.requirements.travelers}</dd></div>
          {budget != null && <div><dt className="text-muted">{labels.budget}</dt><dd className="font-medium">{formatMoney(budget)}</dd></div>}
          {type === 'round_trip' && return_deadline && <div><dt className="text-muted">{labels.returnDeadline}</dt><dd className="font-medium">{formatIndiaTime(return_deadline)}</dd></div>}
        </dl>
      </Section>

      {budget != null && trip.mode_comparison.some((row) => row.budget_fit) && <BudgetComparisonSection trip={trip} />}
      <TransportModesSection trip={trip} />

      {weather.length > 0 && (
        <Section title={labels.weather}>
          <div className="grid gap-3 sm:grid-cols-2">
            {weather.map((forecast) => (
              <article key={`${forecast.destination}-${forecast.date}`} className="rounded-xl bg-paper p-3 text-sm">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-semibold">{forecast.destination} · {formatDate(forecast.date)}</p>
                  <WeatherStatusBadge status={forecast.status} trip={trip} />
                </div>
                <p className="mt-2 text-muted">{forecast.summary}</p>
                <p className="mt-1"><span className="text-muted">{labels.temperature}:</span> {formatWeatherTemperature(forecast.temperature_min_c, forecast.temperature_max_c, labels.notProvided)}</p>
                <p className="mt-1"><span className="text-muted">{labels.rain}:</span> {formatWeatherRain(forecast.rain_chance_percent, forecast.precipitation_mm, labels.notProvided)}</p>
                <p className="mt-1 text-xs text-muted">{labels.source}: {forecast.source} · {labels.observed} {formatIndiaTime(forecast.observed_at)}</p>
                {forecast.note && <p className="mt-1 text-xs text-muted">{forecast.note}</p>}
              </article>
            ))}
          </div>
        </Section>
      )}

      <Notices trip={trip} />
      <FollowUps trip={trip} onFill={onFillFollowup} />

      <DailyCosts trip={trip} />

      <Section title={labels.hotels}>
        {hotels.length === 0 ? <p className="text-sm text-muted">{labels.noHotels}</p> : (
          <div className="space-y-3">
            {hotels.map(({ key, destination, summary, links }) => (
              <article key={key} className="rounded-xl bg-paper p-3 text-sm">
                <p className="font-semibold capitalize">{destination}</p>
                {summary && summary.check_out > summary.check_in && <p className="mt-1 text-muted">{formatDate(summary.check_in)} {labels.to} {formatDate(summary.check_out)}</p>}
                {summary && summary.check_out === summary.check_in && summary.basis && <p className="mt-1 text-muted">{labels.hotelReference} {formatDate(summary.check_in)}</p>}
                <p className="mt-1"><span className="text-muted">{labels.averageNightly}:</span> <span className="font-semibold">{summary?.average_nightly != null ? formatMoney(summary.average_nightly.replace(/\.00$/, '')) : labels.unavailable}</span></p>
                {summary?.minimum_nightly != null && summary.maximum_nightly != null && summary.minimum_nightly !== summary.maximum_nightly && (
                  <p className="mt-1 text-muted">{labels.nightlyRange}: {formatMoney(summary.minimum_nightly)} – {formatMoney(summary.maximum_nightly)}</p>
                )}
                {summary?.basis && <p className="mt-1 text-xs text-muted">{labels.hotelRatesBasis[summary.basis]}{summary.basis !== 'estimate' && summary.sources.length > 0 && ` · ${summary.sources.join(', ')}`}{summary.observed_at && ` · ${labels.observed} ${formatIndiaTime(summary.observed_at)}`}</p>}
                {links.length > 0 && <div className="mt-3"><p className="mb-2 text-muted">{labels.bookNow}:</p><BookingButtons links={links} trip={trip} /></div>}
              </article>
            ))}
          </div>
        )}
      </Section>

      <TripTotal trip={trip} />

      <Section title={labels.dayWiseItinerary}>
        {trip.itinerary_days.length === 0 ? <p className="text-sm text-muted">{labels.noItinerary}</p> : <ol className="space-y-4">{trip.itinerary_days.map((day) => <li key={`${day.day}-${day.date}`}><h4 className="font-semibold">{labels.day} {day.day} · {formatDate(day.date)} · {day.destination}</h4>{day.activities.length === 0 ? <p className="mt-1 text-sm text-muted">{labels.noActivities}</p> : <ul className="mt-2 space-y-2 border-l-2 border-teal/30 pl-4">{day.activities.map((activity, index) => <li key={`${index}-${activity.title}`} className="text-sm"><p className="font-medium">{activity.title}</p><p className="text-muted">{activity.location}</p>{(activity.starts_at || activity.ends_at) && <p className="text-xs text-muted">{activity.starts_at ? formatIndiaTime(activity.starts_at) : labels.notProvided} {labels.to} {activity.ends_at ? formatIndiaTime(activity.ends_at) : labels.notProvided}</p>}{activity.notes && <p className="mt-1 text-muted">{activity.notes}</p>}</li>)}</ul>}</li>)}</ol>}
      </Section>

      <Section title={labels.attractions}>
        {attractions.attractions.length === 0 && attractions.fallbacks.length === 0 && <p className="text-sm text-muted">{labels.noAttractions}</p>}
        <ul className="space-y-3">
          {attractions.attractions.map((attraction) => <li key={`${attraction.destination}-${attraction.name}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{attraction.name}</p><p className="text-xs text-muted">{attraction.destination}{attraction.category ? ` · ${attraction.category}` : ''}</p><p className="mt-1 text-muted">{attraction.description}</p>{(attraction.entry_fee.amount != null || (attraction.entry_fee.amount_min != null && attraction.entry_fee.amount_max != null)) && <p className="mt-1">{labels.entryFee}: <Price quote={attraction.entry_fee} unavailable={labels.unavailable} /></p>}<div className="mt-2 flex flex-wrap gap-3"><ExternalLink href={attraction.source_url}>{labels.primarySource}</ExternalLink>{attraction.additional_source_urls.map((url, sourceIndex) => <ExternalLink key={url} href={url}>{labels.additionalSource} {sourceIndex + 1}</ExternalLink>)}</div></li>)}
          {attractions.fallbacks.map((fallback) => <li key={fallback.destination} className="rounded-xl bg-paper p-3 text-sm text-muted">{labels.attractionUnavailablePrefix} {fallback.destination} {labels.attractionUnavailableSuffix}{fallback.reasonText ? ` (${fallback.reasonText})` : fallback.reason ? ` (${labels.sourceReason[fallback.reason]})` : ''}.</li>)}
        </ul>
      </Section>

      {destinationTips.length > 0 && <Section title={labels.destinationTips}>
        <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-muted">{labels.curated}</p>
        <ul className="space-y-3">{destinationTips.map((tip) => <li key={`${tip.title}-${tip.source_url}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{tip.title}</p><p className="mt-1 text-muted">{tip.snippet}</p><p className="mt-2 text-xs text-muted">{labels.updated} {formatDate(tip.updated_at)} · <ExternalLink href={tip.source_url}>{labels.source}</ExternalLink></p></li>)}</ul>
      </Section>}

    </div>
  )
}
