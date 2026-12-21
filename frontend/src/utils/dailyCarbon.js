// Daily carbon (#12, CONTRACTS C6): each itinerary day may carry
// `carbon: {kg, breakdown, method: "estimate", basis}` from the backend
// (services/carbon_daily.py). An older backend sends none: show nothing.
import { fmtNumber } from '../i18n/format'

/** A day's estimated CO₂e in kg, or null when the day has no usable figure. */
export function dailyCarbonKg(day) {
  const raw = day?.carbon?.kg
  if (raw == null || typeof raw === 'boolean') return null
  const kg = Number(raw)
  return Number.isFinite(kg) && kg >= 0 ? kg : null
}

/** The backend's explanation of a day's figure, or null. */
export function dailyCarbonBasis(day) {
  const b = day?.carbon?.basis
  return typeof b === 'string' && b.trim() ? b.trim() : null
}

/** "12" / "3.4": whole kg from 10 up, one decimal below. */
export const fmtCarbonKg = (kg) => fmtNumber(kg, { maximumFractionDigits: kg < 10 ? 1 : 0 })
