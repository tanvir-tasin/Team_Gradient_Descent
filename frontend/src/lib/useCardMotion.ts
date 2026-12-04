import { useRef } from 'react'
import gsap from 'gsap'
import { useGSAP } from '@gsap/react'

/** When a different DMA is shown the card settles in, and the score counts to its value. */
export function useCardMotion<T extends HTMLElement>(shown: string | undefined, priority: number | undefined) {
  const card = useRef<T>(null)
  const score = useRef<HTMLSpanElement>(null)
  useGSAP(
    () => {
      if (!shown || !card.current) return
      const mm = gsap.matchMedia()
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        gsap.from(card.current, { opacity: 0, y: 8, duration: 0.32, ease: 'power3.out' })
      })
      return () => mm.revert()
    },
    { dependencies: [shown] },
  )
  useGSAP(
    () => {
      if (priority === undefined || !score.current) return
      const node = score.current
      const from = { value: Number(node.textContent) || 0 }
      const mm = gsap.matchMedia()
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        gsap.to(from, { value: priority, duration: 0.6, ease: 'power2.out', onUpdate: () => (node.textContent = from.value.toFixed(1)) })
      })
      return () => {
        mm.revert()
        node.textContent = priority.toFixed(1)
      }
    },
    { dependencies: [priority] },
  )
  return { card, score }
}
