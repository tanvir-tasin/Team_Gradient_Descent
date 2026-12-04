// Shared frame for record pages (one DMA, one case): the bar that steps between records,
// the figures in the header, and a titled card.

import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, ChevronLeft, ChevronRight, type LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

export interface Neighbour {
  to: string
  label: string
}

function Step({ target, name, children }: { target?: Neighbour; name: string; children: ReactNode }) {
  if (!target) {
    return (
      <Button variant="outline" size="icon" disabled aria-label={name}>
        {children}
      </Button>
    )
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button asChild variant="outline" size="icon">
          <Link to={target.to} aria-label={`${name}: ${target.label}`}>
            {children}
          </Link>
        </Button>
      </TooltipTrigger>
      <TooltipContent>{target.label}</TooltipContent>
    </Tooltip>
  )
}

/** Back to the list on the left; step to the record before or after on the right. */
export function RecordNav({ back, position, total, previous, next }: { back: Neighbour; position: number; total: number; previous?: Neighbour; next?: Neighbour }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <Button asChild variant="ghost" className="-ml-2">
        <Link to={back.to}>
          <ArrowLeft aria-hidden /> {back.label}
        </Link>
      </Button>
      <div className="flex items-center gap-2">
        {position > 0 && (
          <span className="text-sm text-muted-foreground tabular-nums">
            {position} of {total}
          </span>
        )}
        <Step target={previous} name="Previous">
          <ChevronLeft aria-hidden />
        </Step>
        <Step target={next} name="Next">
          <ChevronRight aria-hidden />
        </Step>
      </div>
    </div>
  )
}

export function Metric({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 px-3 first:pl-0 last:pr-0 lg:px-5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">{children}</dd>
    </div>
  )
}

export function Section({ title, icon: Icon, aside, className, children }: { title: string; icon: LucideIcon; aside?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <Card className={cn('min-w-0 gap-3 p-4 md:p-5', className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Icon className="size-4 text-primary" aria-hidden />
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </Card>
  )
}
