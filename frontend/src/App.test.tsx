import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { searchFromUrl } from './search'
import type { Info, JourneysResult, Station } from './api'
import { BANDS } from './bands'

const info: Info = {
  first_date: '2026-11-18', last_date: '2026-12-10', data_until: '2026-12-08',
  default_date: '2026-12-10', bands: BANDS,
}
const stations: Station[] = [{ eva: 8098160, name: 'Berlin Hbf' }, { eva: 8002549, name: 'Hamburg Hbf' }]
const shares = (values: number[]) => BANDS.map((band, i) => ({ band, probability: values[i] }))
const journeys: JourneysResult = {
  day: '2026-12-10',
  timetable_day: '2026-12-03',
  notes: ['Trains are taken from Thursday 3 December, assuming the same ones run again.'],
  journeys: [{
    train: 'ICE 608', category: 'ICE', number: '608', towards: 'Hamburg-Altona',
    departure: '2026-12-10T05:27:00', arrival: '2026-12-10T07:25:00', minutes: 118,
    departure_bands: shares([0.88, 0.06, 0.02, 0.01, 0, 0.03]),
    arrival_bands: shares([0.3, 0.38, 0.17, 0.08, 0.04, 0.03]),
    actual: null,
  }],
}

function respond(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
}

let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  fetchMock = vi.fn((url: string) => {
    if (url === '/api/info') return respond(info)
    if (url === '/api/stations') return respond(stations)
    if (url.startsWith('/api/journeys')) return respond(journeys)
    return respond({ detail: 'Not found' }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

async function searchBerlinHamburg() {
  const user = userEvent.setup()
  render(<App />)
  await user.type(await screen.findByLabelText('From'), 'Berlin Hbf')
  await user.type(screen.getByLabelText('To'), 'Hamburg Hbf')
  await user.click(screen.getByRole('button', { name: 'Show trains' }))
  return user
}

describe('App', () => {
  it('starts on the default day', async () => {
    render(<App />)
    expect(await screen.findByLabelText('Day')).toHaveValue('2026-12-10')
  })

  it('asks the API for the trains and shows the outlook of each', async () => {
    await searchBerlinHamburg()
    expect(fetchMock).toHaveBeenCalledWith('/api/journeys?origin=8098160&destination=8002549&date=2026-12-10')
    const card = await screen.findByRole('article')
    expect(within(card).getByText('ICE 608')).toBeInTheDocument()
    expect(within(card).getByText('Probably on time')).toBeInTheDocument()
    expect(within(card).getByText('88% chance · otherwise likeliest 6–15 min late')).toBeInTheDocument()
    expect(within(card).getByText('Probably 6–15 min late')).toBeInTheDocument()
    expect(within(card).getByText('70% chance late · 6–15 min: 38%')).toBeInTheDocument()
    expect(screen.getByText(/taken from Thursday 3 December/)).toBeInTheDocument()
  })

  it('opens a train to show the full distributions and a table', async () => {
    const user = await searchBerlinHamburg()
    await user.click(await screen.findByRole('button', { expanded: false }))
    const table = screen.getByRole('table')
    const row = within(table).getByRole('row', { name: /6–15 min/ })
    expect(row).toHaveTextContent('6–15 min6%38%')
    expect(screen.getAllByRole('group', { name: /^Arriving at Hamburg Hbf/ })).toHaveLength(2)
  })

  it('asks for stations from the list', async () => {
    const user = userEvent.setup()
    render(<App />)
    await user.type(await screen.findByLabelText('From'), 'Atlantis')
    await user.type(screen.getByLabelText('To'), 'Hamburg Hbf')
    await user.click(screen.getByRole('button', { name: 'Show trains' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Pick where you start')
    expect(fetchMock).not.toHaveBeenCalledWith(expect.stringContaining('/api/journeys'))
  })

  it('swaps the stations', async () => {
    const user = userEvent.setup()
    render(<App />)
    await user.type(await screen.findByLabelText('From'), 'Berlin Hbf')
    await user.click(screen.getByRole('button', { name: 'Swap stations' }))
    expect(screen.getByLabelText('To')).toHaveValue('Berlin Hbf')
    expect(screen.getByLabelText('From')).toHaveValue('')
  })

  it('shows the API’s message when it refuses', async () => {
    fetchMock.mockImplementation((url: string) =>
      url.startsWith('/api/journeys') ? respond({ detail: 'Pick a day from 2026-11-18 to 2026-12-10' }, 400)
        : url === '/api/info' ? respond(info) : respond(stations))
    await searchBerlinHamburg()
    expect(await screen.findByRole('alert')).toHaveTextContent('Pick a day from 2026-11-18 to 2026-12-10')
  })

  it('says when the service is not running', async () => {
    fetchMock.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('db-model-serve')
  })

  it('runs a search given in the address, and puts each search there', async () => {
    window.history.replaceState(null, '', '/?from=Berlin%20Hbf&to=Hamburg%20Hbf&date=2026-12-09')
    render(<App />)
    expect(await screen.findByRole('article')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/journeys?origin=8098160&destination=8002549&date=2026-12-09')
    expect(screen.getByLabelText('From')).toHaveValue('Berlin Hbf')
    expect(window.location.search).toBe('?from=Berlin+Hbf&to=Hamburg+Hbf&date=2026-12-09')
  })
})

describe('searchFromUrl', () => {
  it('needs two known, different stations', () => {
    expect(searchFromUrl('?from=Berlin%20Hbf&to=Atlantis', stations, info)).toBeNull()
    expect(searchFromUrl('?from=Berlin%20Hbf&to=Berlin%20Hbf', stations, info)).toBeNull()
    expect(searchFromUrl('', stations, info)).toBeNull()
  })

  it('falls back to the default day when the day is missing or out of range', () => {
    expect(searchFromUrl('?from=Berlin%20Hbf&to=Hamburg%20Hbf&date=2027-01-01', stations, info)?.date)
      .toBe('2026-12-10')
    expect(searchFromUrl('?from=Berlin%20Hbf&to=Hamburg%20Hbf', stations, info)?.date).toBe('2026-12-10')
  })
})
