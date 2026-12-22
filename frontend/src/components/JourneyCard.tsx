// One train between the two stations: times, the most likely delay, and the
// full distributions on demand.

import { useId, useState } from 'react'
import type { Band, BandProbability, Journey } from '../api'
import { BANDS, BAND_LABELS, clock, delayPhrase, duration, face, outlook, percent, probabilityOf } from '../bands'
import { BandBar } from './BandBar'

interface Props {
  journey: Journey
  from: string
  to: string
}

// On time or the likeliest delay, and the chance of being late.
function Verdict({ label, bands }: { label: string; bands: BandProbability[] }) {
  const { headline, detail } = outlook(bands)
  return (
    <div className="verdict">
      <span className="verdict__face" aria-hidden="true">{face(probabilityOf(bands, 'on time'))}</span>
      <span className="verdict__text">
        <span className="verdict__label">{label}</span>
        <strong className="verdict__value">{headline}</strong>
        <span className="verdict__words">{detail}</span>
      </span>
    </div>
  )
}

function happened(band: Band | null): string {
  return band === null ? 'unknown' : delayPhrase(band)
}

export function JourneyCard({ journey, from, to }: Props) {
  const [open, setOpen] = useState(false)
  const detailsId = useId()
  const leaving = `Leaving ${from}`
  const arriving = `Arriving at ${to}`

  return (
    <article className={`journey ${open ? 'journey--open' : ''}`}>
      <button
        type="button"
        className="journey__summary"
        aria-expanded={open}
        aria-controls={detailsId}
        onClick={() => setOpen(!open)}
      >
        <div className="journey__times">
          <span className="journey__clock">{clock(journey.departure)}</span>
          <span className="journey__arrow" aria-hidden="true">→</span>
          <span className="journey__clock">{clock(journey.arrival)}</span>
          <span className="journey__meta">
            <span className="journey__train">{journey.train}</span>
            {journey.towards && <span> towards {journey.towards}</span>}
            <span> · {duration(journey.minutes)}</span>
          </span>
        </div>
        <div className="journey__verdicts">
          <div>
            <Verdict label="Leaves" bands={journey.departure_bands} />
            <BandBar title={leaving} bands={journey.departure_bands} size="thin" />
          </div>
          <div>
            <Verdict label="Arrives" bands={journey.arrival_bands} />
            <BandBar title={arriving} bands={journey.arrival_bands} size="thin" />
          </div>
        </div>
        <span className="journey__chevron" aria-hidden="true">{open ? '▴' : '▾'}</span>
      </button>

      {open && (
        <div className="journey__details" id={detailsId}>
          <h3>{leaving} at {clock(journey.departure)}</h3>
          <BandBar title={leaving} bands={journey.departure_bands} />
          <h3>{arriving} at {clock(journey.arrival)}</h3>
          <BandBar title={arriving} bands={journey.arrival_bands} />

          <table className="journey__table">
            <caption>Chance of each delay</caption>
            <thead>
              <tr>
                <th scope="col">Delay</th>
                <th scope="col">Leaving</th>
                <th scope="col">Arriving</th>
              </tr>
            </thead>
            <tbody>
              {BANDS.map((band) => (
                <tr key={band}>
                  <th scope="row">{BAND_LABELS[band]}</th>
                  <td>{percent(probabilityOf(journey.departure_bands, band))}</td>
                  <td>{percent(probabilityOf(journey.arrival_bands, band))}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {journey.actual && (
            <p className="journey__actual">
              <strong>What actually happened:</strong> it left {happened(journey.actual.departure)} and
              arrived {happened(journey.actual.arrival)}.
            </p>
          )}
        </div>
      )}
    </article>
  )
}
