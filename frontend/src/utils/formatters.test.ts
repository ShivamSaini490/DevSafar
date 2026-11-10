import { describe, expect, it } from 'vitest'
import {
  feasibilityLabel,
  formatDate,
  formatIndiaTime,
  formatMoney,
  formatPrice,
  formatWeatherRain,
  formatWeatherTemperature,
  priceStatusLabel,
  resolvePriceStatus,
} from './formatters.ts'

describe('trip formatters', () => {
  it('formats decimal strings without float arithmetic and preserves null as not provided', () => {
    expect(formatMoney('1234567.50')).toBe('₹12,34,567.50')
    expect(formatMoney('0')).toBe('₹0')
    expect(formatMoney(null)).toBe('Not provided')
  })

  it('formats single prices, ranges and unavailable prices without inventing zero', () => {
    expect(formatPrice({ amount: '1200', currency: 'INR' })).toBe('₹1,200')
    expect(formatPrice({ amount: null, amount_min: '1200', amount_max: '1800', currency: 'INR' }))
      .toBe('₹1,200 - ₹1,800')
    expect(formatPrice({ amount: null, currency: 'INR' })).toBe('Unavailable')
  })

  it('maps current and legacy price provenance to honest status badges', () => {
    expect([
      priceStatusLabel('live_search_result'),
      priceStatusLabel('previous'),
      priceStatusLabel('estimated'),
      priceStatusLabel('formula_estimate'),
      priceStatusLabel('unavailable'),
      priceStatusLabel('stale_snapshot'),
    ]).toEqual([
      'Live search',
      'Last recorded',
      'Estimated from history',
      'Rough estimate (formula)',
      'Unavailable',
      'Last recorded',
    ])
    expect(resolvePriceStatus(undefined, 'estimate', 'fuel_formula')).toBe('formula_estimate')
    expect(resolvePriceStatus(undefined, 'unknown')).toBe('unavailable')
  })

  it('formats weather temperatures and rain without inventing missing values', () => {
    expect(formatWeatherTemperature('24', '30')).toBe('24–30°C')
    expect(formatWeatherTemperature('24', null)).toBe('24°C')
    expect(formatWeatherTemperature(null, null)).toBe('Not provided')
    expect(formatWeatherRain(35, '2.4')).toBe('35% · 2.4 mm')
    expect(formatWeatherRain(null, null)).toBe('Not provided')
  })

  it('formats dates and instants in Asia/Kolkata', () => {
    expect(formatDate('2026-11-02')).toContain('2 Nov 2026')
    const formatted = formatIndiaTime('2026-11-02T04:30:00Z')
    expect(formatted).toContain('2 Nov 2026')
    expect(formatted).toMatch(/10:00\s*am/i)
    expect(formatted).toContain('IST')
    expect(formatIndiaTime(null)).toBe('Not provided')
  })

  it('uses the required tri-state feasibility labels', () => {
    expect(feasibilityLabel(true)).toBe('Feasible')
    expect(feasibilityLabel(false)).toBe('Not feasible')
    expect(feasibilityLabel(null)).toBe('Not verified')
  })
})
