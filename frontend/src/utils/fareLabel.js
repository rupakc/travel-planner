// What a fare's price covers, said on every card that prints one.
// A live fare is the total for all travellers together; an AI-written fare
// is per person (utils/tripCost.js). The same "$1,640" used to be labelled
// "per person" in both cases.
import i18n from '../i18n'
import { fareForParty, isPartyFare, partySize } from './tripCost'

export const travellersOf = (searchData) => partySize(searchData).travellers

/** "per person", or "total for 2 travellers" for a live fare of a party. */
export function fareUnitLabel(fare, travellers, { roundTrip = false } = {}) {
  const n = Number.isInteger(travellers) && travellers >= 1 ? travellers : 1
  if (isPartyFare(fare) && n > 1) {
    return i18n.t(roundTrip ? 'results:flights.roundTripPartyTotal' : 'results:flights.partyTotal', { count: n })
  }
  return i18n.t(roundTrip ? 'results:flights.roundTripPerPerson' : 'results:flights.perPerson')
}

/** The sum of the chosen fares for the whole party (fares without a price add nothing). */
export function faresForParty(fares, travellers) {
  return (Array.isArray(fares) ? fares : []).reduce((sum, f) => sum + (fareForParty(f, travellers) ?? 0), 0)
}

/** "for 2 travellers" — the unit of a party total; empty for one traveller. */
export function partyUnitLabel(travellers) {
  return travellers > 1 ? i18n.t('results:flights.forTravellers', { count: travellers }) : ''
}
