import { useEffect, useState } from 'react'

const QUERY = '(max-width: 767.98px)'

/** True below the medium breakpoint, where the split pane becomes list then detail page. */
export function useIsNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(QUERY).matches)
  useEffect(() => {
    const media = window.matchMedia(QUERY)
    const update = () => setNarrow(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  return narrow
}
