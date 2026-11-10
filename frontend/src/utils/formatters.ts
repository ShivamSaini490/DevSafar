import type { PriceStatus, PriceType } from '../types/trip.ts'

const INDIA_TIME_ZONE = 'Asia/Kolkata'

export function feasibilityLabel(value: boolean | null): 'Feasible' | 'Not feasible' | 'Not verified' {
  if (value === true) return 'Feasible'
  if (value === false) return 'Not feasible'
  return 'Not verified'
}

export function formatMoney(amount: string | null | undefined, currency = 'INR'): string {
  if (amount == null) return 'Not provided'
  const match = amount.trim().match(/^(\d+)(?:\.(\d+))?$/)
  if (!match) return `${currency} ${amount}`

  const [, integer, fraction] = match
  const lastThree = integer.slice(-3)
  const leading = integer.slice(0, -3)
  const groupedLeading = leading.replace(/\B(?=(\d{2})+(?!\d))/g, ',')
  const grouped = leading ? `${groupedLeading},${lastThree}` : lastThree
  const decimals = fraction ? `.${fraction}` : ''
  return currency === 'INR' ? `₹${grouped}${decimals}` : `${currency} ${grouped}${decimals}`
}

export function formatDate(value: string | null): string {
  if (value === null) return 'Not provided'
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!match) return value
  const [, year, month, day] = match
  const date = new Date(`${year}-${month}-${day}T00:00:00+05:30`)
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: INDIA_TIME_ZONE,
  }).format(date)
}

export function formatIndiaTime(value: string | null): string {
  if (value === null) return 'Not provided'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return `${new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
    timeZone: INDIA_TIME_ZONE,
  }).format(date)} IST`
}

export function formatDuration(minutes: number | null): string {
  if (minutes === null) return 'Unknown duration'
  const hours = Math.floor(minutes / 60)
  const remainder = minutes % 60
  if (hours === 0) return `${remainder} min`
  return remainder === 0 ? `${hours} hr` : `${hours} hr ${remainder} min`
}

export function formatDurationRange(
  minimum: number | null | undefined,
  maximum: number | null | undefined,
  single?: number | null,
): string {
  if (minimum != null && maximum != null) {
    return minimum === maximum
      ? formatDuration(minimum)
      : `${formatDuration(minimum)} - ${formatDuration(maximum)}`
  }
  return formatDuration(single ?? null)
}

interface PriceLike {
  amount: string | null
  amount_min?: string | null
  amount_max?: string | null
  currency?: string
}

export function formatPrice(price: PriceLike, unavailable = 'Unavailable'): string {
  if (price.amount != null) return formatMoney(price.amount, price.currency)
  if (price.amount_min != null && price.amount_max != null) {
    if (price.amount_min === price.amount_max) {
      return formatMoney(price.amount_min, price.currency)
    }
    return `${formatMoney(price.amount_min, price.currency)} - ${formatMoney(price.amount_max, price.currency)}`
  }
  return unavailable
}

export function resolvePriceStatus(
  status: PriceStatus | undefined,
  priceType: PriceType,
  source = '',
): PriceStatus {
  if (status) return status
  if (priceType === 'live_quote') return 'live_search_result'
  if (priceType === 'unknown') return 'unavailable'
  return ['configured_rule', 'distance_formula', 'fuel_formula', 'stub', 'tier_assumption']
    .includes(source) ? 'formula_estimate' : 'estimated'
}

export function priceStatusLabel(status: PriceStatus): string {
  switch (status) {
    case 'live_search_result': return 'Live search'
    case 'previous':
    case 'stale_snapshot': return 'Last recorded'
    case 'estimated': return 'Estimated from history'
    case 'formula_estimate': return 'Rough estimate (formula)'
    case 'unavailable': return 'Unavailable'
  }
}

export function priceTypeLabel(value: PriceType): string {
  return value === 'live_quote' ? 'live_quote' : value
}

export function formatWeatherTemperature(
  minimum: string | null | undefined,
  maximum: string | null | undefined,
  unavailable = 'Not provided',
): string {
  if (minimum == null && maximum == null) return unavailable
  if (minimum == null) return `${maximum}°C`
  if (maximum == null || minimum === maximum) return `${minimum}°C`
  return `${minimum}–${maximum}°C`
}

export function formatWeatherRain(
  chance: number | null | undefined,
  precipitation: string | null | undefined,
  unavailable = 'Not provided',
): string {
  const parts = [
    chance == null ? null : `${chance}%`,
    precipitation == null ? null : `${precipitation} mm`,
  ].filter((value): value is string => value !== null)
  return parts.length ? parts.join(' · ') : unavailable
}
