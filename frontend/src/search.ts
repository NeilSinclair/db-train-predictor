// Searches kept in the address, so a search can be bookmarked or shared.

import type { Info, Station } from './api'
import type { Search } from './components/SearchForm'

/** A search given in the address, e.g. ?from=Berlin%20Hbf&to=Hamburg%20Hbf&date=2026-12-10. */
export function searchFromUrl(query: string, stations: Station[], info: Info): Search | null {
  const params = new URLSearchParams(query)
  const byName = (name: string | null) => stations.find((s) => s.name === name)
  const origin = byName(params.get('from'))
  const destination = byName(params.get('to'))
  const date = params.get('date')
  if (!origin || !destination || origin.eva === destination.eva) return null
  const inRange = date !== null && date >= info.first_date && date <= info.last_date
  return { origin, destination, date: inRange ? date : info.default_date }
}
