// Where from, where to, and which day.

import { useId, useState, type FormEvent } from 'react'
import type { Info, Station } from '../api'

export interface Search {
  origin: Station
  destination: Station
  date: string
}

interface Props {
  info: Info
  stations: Station[]
  busy: boolean
  onSearch: (search: Search) => void
  /** A search to start from, e.g. one given in the address. */
  initial?: Search | null
}

function find(stations: Station[], name: string): Station | undefined {
  const wanted = name.trim().toLowerCase()
  return stations.find((s) => s.name.toLowerCase() === wanted)
}

export function SearchForm({ info, stations, busy, onSearch, initial }: Props) {
  const listId = useId()
  const [from, setFrom] = useState(initial?.origin.name ?? '')
  const [to, setTo] = useState(initial?.destination.name ?? '')
  const [date, setDate] = useState(initial?.date ?? info.default_date)
  const [problem, setProblem] = useState<string | null>(null)

  function submit(event: FormEvent) {
    event.preventDefault()
    const origin = find(stations, from)
    const destination = find(stations, to)
    if (!origin || !destination) {
      setProblem(`Pick ${!origin ? 'where you start' : 'where you’re going'} from the list of stations.`)
      return
    }
    if (origin.eva === destination.eva) {
      setProblem('Pick two different stations.')
      return
    }
    setProblem(null)
    onSearch({ origin, destination, date })
  }

  function swap() {
    setFrom(to)
    setTo(from)
  }

  return (
    <form className="search" onSubmit={submit}>
      <datalist id={listId}>
        {stations.map((s) => <option key={s.eva} value={s.name} />)}
      </datalist>
      <div className="search__stations">
        <label className="field">
          <span>From</span>
          <input list={listId} value={from} onChange={(e) => setFrom(e.target.value)}
            placeholder="e.g. Berlin Hbf" autoComplete="off" />
        </label>
        <button type="button" className="search__swap" onClick={swap} aria-label="Swap stations">⇄</button>
        <label className="field">
          <span>To</span>
          <input list={listId} value={to} onChange={(e) => setTo(e.target.value)}
            placeholder="e.g. Hamburg Hbf" autoComplete="off" />
        </label>
      </div>
      <div className="search__row">
        <label className="field field--date">
          <span>Day</span>
          <input type="date" value={date} min={info.first_date} max={info.last_date}
            onChange={(e) => setDate(e.target.value)} required />
        </label>
        <button type="submit" className="search__go" disabled={busy}>
          {busy ? 'Looking…' : 'Show trains'}
        </button>
      </div>
      {problem && <p className="search__problem" role="alert">{problem}</p>}
    </form>
  )
}
