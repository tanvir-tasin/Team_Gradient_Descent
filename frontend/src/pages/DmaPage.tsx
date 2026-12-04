// Pattern 2, Detail / Record: one DMA's decision card on its own page.

import { Link, useParams } from 'react-router-dom'
import { DmaDetail } from '@/components/DmaDetail'

export function DmaPage() {
  const { dmaId = '' } = useParams()
  return (
    <div className="space-y-4">
      <nav aria-label="Breadcrumb" className="text-sm text-muted-foreground">
        <Link to="/" className="hit inline-flex items-center text-primary underline-offset-2 hover:underline">
          Priority queue
        </Link>{' '}
        › {dmaId}
      </nav>
      <div className="rounded-lg border bg-card p-4">
        <DmaDetail dmaId={dmaId} />
      </div>
    </div>
  )
}
