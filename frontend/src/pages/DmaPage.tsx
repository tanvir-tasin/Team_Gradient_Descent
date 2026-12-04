// Pattern 2, Detail / Record: one DMA's decision card on its own page.

import { Link, useParams } from 'react-router-dom'
import { DmaDetail } from '@/components/DmaDetail'

export function DmaPage() {
  const { dmaId = '' } = useParams()
  return (
    <div className="space-y-4">
      <nav aria-label="Breadcrumb" className="text-sm text-muted-foreground">
        <Link to="/" className="hit inline-flex items-center link-draw text-primary">
          Priority queue
        </Link>{' '}
        › {dmaId}
      </nav>
      <div className="surface p-4 md:p-5">
        <DmaDetail dmaId={dmaId} />
      </div>
    </div>
  )
}
