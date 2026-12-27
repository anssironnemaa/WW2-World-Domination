import { NATION_COLORS } from '../../store/gameStore'
import type { Nation } from '../../data/types'

const FALLBACK = NATION_COLORS.Neutral

// Colours every territory by owner and thickens the borders between different
// owners, so empires and fronts read at a glance.
export function paintOwnership(svg: SVGElement, ownerOf: (zoneId: string) => Nation | undefined, highlight?: (zoneId: string) => boolean): void {
  svg.querySelectorAll<SVGPathElement>('path.territory').forEach(el => {
    const color = NATION_COLORS[ownerOf(el.id) ?? 'Neutral'] ?? FALLBACK
    const lit = highlight?.(el.id) ?? false
    el.style.fill = color
    el.style.stroke = lit ? '#ffe066' : color
    el.style.strokeWidth = lit ? '3' : ''
  })
  svg.querySelectorAll<SVGPathElement>('path.border').forEach(el => {
    el.classList.toggle('national', ownerOf(el.dataset.a ?? '') !== ownerOf(el.dataset.b ?? ''))
  })
}

export function outlineZone(svg: SVGElement, zoneId: string | null): void {
  const shape = zoneId ? svg.querySelector(`#${zoneId}`)?.getAttribute('d') : null
  svg.querySelector('#map-selection')?.setAttribute('d', shape ?? '')
}
