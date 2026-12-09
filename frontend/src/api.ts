// Calls the local prediction API (model/src/db_model/api.py).

export type Band = 'on time' | '6-15' | '15-30' | '30-60' | '60+' | 'cancelled'

export interface Info {
  first_date: string
  last_date: string
  data_until: string
  default_date: string
  bands: Band[]
}

export interface Station {
  eva: number
  name: string
}

export interface BandProbability {
  band: Band
  probability: number
}

export interface Journey {
  train: string
  category: string | null
  number: string | null
  towards: string | null
  departure: string
  arrival: string
  minutes: number
  departure_bands: BandProbability[]
  arrival_bands: BandProbability[]
  actual: { departure: Band | null; arrival: Band | null } | null
}

export interface JourneysResult {
  day: string
  timetable_day: string
  notes: string[]
  journeys: Journey[]
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url)
  if (!response.ok) {
    let message = `The prediction service answered ${response.status}.`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      // Not JSON: keep the generic message.
    }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export function fetchInfo(): Promise<Info> {
  return getJson('/api/info')
}

export function fetchStations(): Promise<Station[]> {
  return getJson('/api/stations')
}

export function fetchJourneys(origin: number, destination: number, date: string): Promise<JourneysResult> {
  const params = new URLSearchParams({ origin: String(origin), destination: String(destination), date })
  return getJson(`/api/journeys?${params}`)
}
