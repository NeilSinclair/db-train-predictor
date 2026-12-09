// One probability distribution over the delay bands, as a segmented bar.

import { useState } from 'react'
import type { Band, BandProbability } from '../api'
import { BAND_LABELS, bandColor, bandInk, percent } from '../bands'

interface Props {
  /** Names the bar for screen readers and the tooltip, e.g. "Arriving at Hamburg Hbf". */
  title: string
  bands: BandProbability[]
  /** Tall bars print each share inside its block; thin ones are for dense rows. */
  size?: 'thin' | 'tall'
}

// A block narrower than this prints no label; hover and the table still give it.
const LABEL_MIN = 0.09

export function BandBar({ title, bands, size = 'tall' }: Props) {
  const [active, setActive] = useState<Band | null>(null)
  const shown = bands.filter((b) => b.probability >= 0.0005)
  const total = shown.reduce((sum, b) => sum + b.probability, 0) || 1
  const summary = bands.map((b) => `${BAND_LABELS[b.band]} ${percent(b.probability)}`).join(', ')

  const blocks = shown.map((b, i) => ({
    ...b,
    share: b.probability / total,
    start: shown.slice(0, i).reduce((sum, earlier) => sum + earlier.probability, 0) / total,
  }))
  const hovered = blocks.find((b) => b.band === active)

  return (
    <div className={`band-bar band-bar--${size}`} role="group" aria-label={`${title}: ${summary}`}>
      <div className="band-bar__track">
        {blocks.map((b) => (
          <span
            key={b.band}
            className="band-bar__block"
            data-band={b.band}
            style={{ flexGrow: b.share, background: bandColor(b.band), color: bandInk(b.band) }}
            tabIndex={size === 'tall' ? 0 : -1}
            aria-label={`${BAND_LABELS[b.band]}: ${percent(b.probability)}`}
            onMouseEnter={() => setActive(b.band)}
            onMouseLeave={() => setActive(null)}
            onFocus={() => setActive(b.band)}
            onBlur={() => setActive(null)}
          >
            {size === 'tall' && b.share >= LABEL_MIN ? percent(b.probability) : null}
          </span>
        ))}
      </div>
      {hovered && (
        <div
          className="band-bar__tooltip"
          role="tooltip"
          style={{ left: `${Math.min(Math.max((hovered.start + hovered.share / 2) * 100, 12), 88)}%` }}
        >
          <strong>{percent(hovered.probability)}</strong>
          <span>
            <i className="band-bar__key" style={{ background: bandColor(hovered.band) }} />
            {BAND_LABELS[hovered.band]}
          </span>
        </div>
      )}
    </div>
  )
}
