import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { BandProbability } from '../api'
import { BANDS } from '../bands'
import { BandBar } from './BandBar'

const bands: BandProbability[] = BANDS.map((band, i) => ({ band, probability: [0.62, 0.2, 0.1, 0.05, 0.03, 0][i] }))

describe('BandBar', () => {
  it('names every band and share for screen readers', () => {
    render(<BandBar title="Arriving at Hamburg Hbf" bands={bands} />)
    expect(screen.getByRole('group')).toHaveAccessibleName(
      'Arriving at Hamburg Hbf: On time 62%, 6–15 min 20%, 15–30 min 10%, 30–60 min 5%, 1 h or more 3%, Cancelled 0%',
    )
  })

  it('draws nothing for a zero share and labels only wide blocks', () => {
    const { container } = render(<BandBar title="x" bands={bands} />)
    const blocks = container.querySelectorAll('.band-bar__block')
    expect(blocks).toHaveLength(5)
    expect(blocks[0]).toHaveTextContent('62%')
    expect(blocks[1]).toHaveTextContent('20%')
    expect(blocks[3]).toHaveTextContent('')
  })

  it('shows a tooltip on hover and keyboard focus', () => {
    const { container } = render(<BandBar title="x" bands={bands} />)
    const blocks = container.querySelectorAll('.band-bar__block')
    fireEvent.mouseEnter(blocks[3])
    expect(screen.getByRole('tooltip')).toHaveTextContent('5%30–60 min')
    fireEvent.mouseLeave(blocks[3])
    expect(screen.queryByRole('tooltip')).toBeNull()
    fireEvent.focus(blocks[4])
    expect(screen.getByRole('tooltip')).toHaveTextContent('3%1 h or more')
  })

  it('prints no numbers in a thin bar', () => {
    const { container } = render(<BandBar title="x" bands={bands} size="thin" />)
    expect(container.querySelector('.band-bar__track')).toHaveTextContent('')
  })
})
