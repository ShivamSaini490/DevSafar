import type { ReactNode } from 'react'
import type {
  BookingLink,
  BudgetCategory,
  NoticeSeverity,
  PriceQuote,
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
  groupNotices,
  hotelBookingLinks,
  NOTICE_SEVERITIES,
  orderedTransportGroups,
  supplementalBudgetCategories,
  transportBookingLinks,
  tripLanguage,
  tripType,
} from '../../utils/tripResult.ts'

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

function BookingButtons({ links, trip }: { links: BookingLink[]; trip: TripResponse }) {
  const labels = labelsFor(tripLanguage(trip))
  if (links.length === 0) return <span className="text-muted">{labels.unavailable}</span>
  return (
    <span className="flex flex-wrap gap-2">
      {links.map((link) => {
        const safe = safeHttpsUrl(link.url)
        if (!safe) return null
        const favicon = providerFavicon(safe)
        return (
          <a
            key={`${link.provider}-${link.mode}-${safe}`}
            href={safe}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`${labels.bookNow}: ${link.provider}`}
            className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 font-medium text-teal hover:border-teal"
          >
            <span className="relative grid size-7 shrink-0 place-items-center overflow-hidden rounded-lg bg-mint text-xs font-bold text-teal-deep">
              {providerInitials(link.provider)}
              {favicon && <img src={favicon} alt="" className="absolute inset-0 size-full bg-white object-contain" onError={(event) => event.currentTarget.remove()} />}
            </span>
            {link.provider}
          </a>
        )
      })}
    </span>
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
  const type = tripType(trip)
  const attractions = attractionDisplay(trip)
  const destinationTips = trip.destination_tips ?? []
  const transportGroups = orderedTransportGroups(trip)
  const feasibility = trip.feasible === true ? labels.feasible : trip.feasible === false ? labels.notFeasible : labels.notVerified

  return (
    <div className="mt-3 space-y-4" aria-label={labels.tripResult}>
      <Section title={labels.tripSummary}>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${trip.feasible === true ? 'bg-mint text-teal-deep' : trip.feasible === false ? 'bg-red-50 text-red-800' : 'bg-amber/20 text-ink-soft'}`}>{feasibility}</span>
          <span className="rounded-full px-3 py-1 text-sm font-semibold bg-mint text-teal-deep">{type === 'round_trip' ? labels.roundTrip : labels.oneWay}</span>
          <span className="font-mono text-xs text-muted">{trip.status}</span>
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

      <Section title={labels.transportOptions}>
        {transportGroups.length === 0 ? <p className="text-sm text-muted">{labels.noTransportOptions}</p> : (
          <div className="space-y-4">
            {transportGroups.map((group, groupIndex) => (
              <div key={group.key}>
                <h4 className="font-semibold">{labels.leg} {groupIndex + 1}: {group.origin} {labels.to} {group.destination}</h4>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  {group.options.map((option, index) => {
                    const matchingLeg = (trip.route_legs ?? []).find((leg) => leg.origin === option.origin && leg.destination === option.destination && leg.mode === option.mode)
                    const distance = option.distance_km ?? matchingLeg?.distance_km
                    const bookingLinks = transportBookingLinks(trip, option.mode, option.origin, option.destination, option.travel_date)
                    return (
                      <article key={`${option.mode}-${option.provider}-${index}`} className="rounded-xl bg-paper p-3 text-sm">
                        <p className="font-semibold capitalize">{option.mode === 'road' ? labels.byRoad : option.mode}</p>
                        <p className="mt-1"><span className="text-muted">{labels.duration}:</span> {formatDurationRange(option.duration_minutes_min, option.duration_minutes_max, option.duration_minutes)}</p>
                        <p className="mt-1"><span className="text-muted">{labels.distance}:</span> {distance == null ? labels.notProvided : `${distance} km`}</p>
                        <p className="mt-1"><span className="text-muted">{labels.price}:</span> <PlainPrice quote={option.price} unavailable={labels.unavailable} /></p>
                        <div className="mt-3"><p className="mb-2 text-muted">{labels.bookNow}:</p><BookingButtons links={bookingLinks} trip={trip} /></div>
                      </article>
                    )
                  })}
                  {group.fallbackLegs.map((leg, index) => {
                    const bookingLinks = transportBookingLinks(trip, leg.mode, leg.origin, leg.destination, leg.travel_date)
                    return (
                      <article key={`leg-${leg.mode}-${index}`} className="rounded-xl bg-paper p-3 text-sm">
                        <p className="font-semibold capitalize">{leg.mode === 'road' ? labels.byRoad : leg.mode}</p>
                        <p className="mt-1"><span className="text-muted">{labels.duration}:</span> {formatDurationRange(leg.duration_minutes_min, leg.duration_minutes_max, leg.duration_minutes)}</p>
                        <p className="mt-1"><span className="text-muted">{labels.distance}:</span> {leg.distance_km == null ? labels.notProvided : `${leg.distance_km} km`}</p>
                        <p className="mt-1"><span className="text-muted">{labels.price}:</span> <PlainPrice quote={leg.price} unavailable={labels.unavailable} /></p>
                        <div className="mt-3"><p className="mb-2 text-muted">{labels.bookNow}:</p><BookingButtons links={bookingLinks} trip={trip} /></div>
                      </article>
                    )
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>

      {(trip.weather ?? []).length > 0 && (
        <Section title={labels.weather}>
          <div className="grid gap-3 sm:grid-cols-2">
            {(trip.weather ?? []).map((forecast) => (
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
        {trip.hotels.length === 0 ? <p className="text-sm text-muted">{labels.noHotels}</p> : <div className="grid gap-3 sm:grid-cols-2">{trip.hotels.map((hotel, index) => {
          const bookingLinks = hotelBookingLinks(trip, index)
          return <article key={`${index}-${hotel.name}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{hotel.name}</p><p className="mt-1"><span className="text-muted">{labels.dates}:</span> {formatDate(hotel.check_in)} {labels.to} {formatDate(hotel.check_out)}</p><p className="mt-1"><span className="text-muted">{labels.price}:</span> <PlainPrice quote={hotel.total_price} unavailable={labels.unavailable} /></p><div className="mt-3"><p className="mb-2 text-muted">{labels.bookNow}:</p><BookingButtons links={bookingLinks} trip={trip} /></div></article>
        })}</div>}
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

      <Section title={labels.destinationTips}>
        <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-muted">{labels.curated}</p>
        {destinationTips.length === 0 ? <p className="text-sm text-muted">{labels.noTips}</p> : <ul className="space-y-3">{destinationTips.map((tip) => <li key={`${tip.title}-${tip.source_url}`} className="rounded-xl bg-paper p-3 text-sm"><p className="font-semibold">{tip.title}</p><p className="mt-1 text-muted">{tip.snippet}</p><p className="mt-2 text-xs text-muted">{labels.updated} {formatDate(tip.updated_at)} · <ExternalLink href={tip.source_url}>{labels.source}</ExternalLink></p></li>)}</ul>}
      </Section>

    </div>
  )
}
