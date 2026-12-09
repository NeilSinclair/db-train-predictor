import { useEffect, useState } from 'react'
import { fetchInfo, fetchJourneys, fetchStations, type Info, type JourneysResult, type Station } from './api'
import { longDate } from './bands'
import { JourneyCard } from './components/JourneyCard'
import { Legend } from './components/Legend'
import { SearchForm, type Search } from './components/SearchForm'
import { searchFromUrl } from './search'

function TrainDoodle({ moving }: { moving: boolean }) {
  return (
    <svg className={`doodle ${moving ? 'doodle--moving' : ''}`} viewBox="0 0 120 56" aria-hidden="true">
      <path className="doodle__rail" d="M2 52h116" />
      <g className="doodle__train">
        <rect x="14" y="10" width="78" height="32" rx="14" className="doodle__body" />
        <rect x="24" y="17" width="14" height="11" rx="3" className="doodle__window" />
        <rect x="44" y="17" width="14" height="11" rx="3" className="doodle__window" />
        <rect x="64" y="17" width="16" height="11" rx="3" className="doodle__window" />
        <circle cx="31" cy="34" r="1.6" className="doodle__eye" />
        <circle cx="72" cy="34" r="1.6" className="doodle__eye" />
        <path d="M47 34q4 4 8 0" className="doodle__smile" />
        <circle cx="30" cy="45" r="5" className="doodle__wheel" />
        <circle cx="76" cy="45" r="5" className="doodle__wheel" />
      </g>
    </svg>
  )
}

export default function App() {
  const [info, setInfo] = useState<Info | null>(null)
  const [stations, setStations] = useState<Station[]>([])
  const [search, setSearch] = useState<Search | null>(null)
  const [result, setResult] = useState<JourneysResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([fetchInfo(), fetchStations()])
      .then(([i, s]) => {
        setInfo(i)
        setStations(s)
        const asked = searchFromUrl(window.location.search, s, i)
        if (asked) run(asked)
      })
      .catch(() => setError('Can’t reach the prediction service. Is `uv run db-model-serve` running in model/?'))
  }, [])

  async function run(next: Search) {
    setSearch(next)
    const params = new URLSearchParams({ from: next.origin.name, to: next.destination.name, date: next.date })
    window.history.replaceState(null, '', `?${params}`)
    setBusy(true)
    setError(null)
    try {
      setResult(await fetchJourneys(next.origin.eva, next.destination.eva, next.date))
    } catch (e) {
      setResult(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <header className="hero">
        <TrainDoodle moving={busy || !info} />
        <h1>Will my train be late?</h1>
        <p>Pick a trip and a day. For every train you get the chance of each delay, leaving and arriving.</p>
      </header>

      <main>
        {info ? (
          <SearchForm info={info} stations={stations} busy={busy} onSearch={run} initial={search} />
        ) : (
          !error && <p className="status">Warming up…</p>
        )}

        {error && <p className="status status--error" role="alert">{error}</p>}

        {result && search && !busy && (
          <section className="results" aria-live="polite">
            <h2>
              {search.origin.name} → {search.destination.name}
              <span className="results__day">{longDate(result.day)}</span>
            </h2>
            {result.notes.map((note) => <p key={note} className="results__note">{note}</p>)}
            {result.journeys.length === 0 ? (
              <p className="status">No direct trains found between these stations on that day.</p>
            ) : (
              <>
                <Legend />
                <div className="results__list">
                  {result.journeys.map((j) => (
                    <JourneyCard key={`${j.train}-${j.departure}-${j.arrival}`} journey={j}
                      from={search.origin.name} to={search.destination.name} />
                  ))}
                </div>
              </>
            )}
          </section>
        )}
      </main>

      {info && (
        <footer className="footnote">
          Predictions from delays up to {longDate(info.data_until)}. “On time” means under 6 minutes late,
          as DB counts it. Tap a train to see the whole spread.
        </footer>
      )}
    </div>
  )
}
