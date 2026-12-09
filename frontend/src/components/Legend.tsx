// Names the bands in bar order, with their colours.

import { BANDS, BAND_LABELS, bandColor } from '../bands'

export function Legend() {
  return (
    <ul className="legend" aria-label="Delay bands">
      {BANDS.map((band) => (
        <li key={band}>
          <i className="legend__key" style={{ background: bandColor(band) }} />
          {BAND_LABELS[band]}
        </li>
      ))}
    </ul>
  )
}
