// Pattern 1, List / Index: scan and manage cases. Table and Board are two views of the same
// records; search and the status filter apply to both.

import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowDown, ArrowUp, ChevronRight, Columns3, Rows3, Search } from 'lucide-react'
import { useCases } from '@/api/hooks'
import type { Case } from '@/api/types'
import { humanise, localTime, nextStepLabel, statusLabel } from '@/lib/labels'
import { Empty, ErrorNote, Pager, Segmented, StatusBadge } from '@/components/bits'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { ScrollArea, ScrollBar } from '@/components/ui/scroll-area'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 10
const STAGES = ['new', 'assigned', 'acknowledged', 'in_progress', 'escalated', 'resolved', 'closed', 'closed_false_positive'] as const
type Scope = 'all' | 'open' | 'closed'
type SortKey = 'case_ref' | 'status' | 'updated_at'

function SortHead({ label, active, dir, onClick, className }: { label: string; active: boolean; dir: 'asc' | 'desc'; onClick: () => void; className?: string }) {
  const Icon = dir === 'asc' ? ArrowUp : ArrowDown
  return (
    <TableHead className={className} aria-sort={active ? (dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button onClick={onClick} className="-mx-2 inline-flex min-h-9 items-center gap-1 rounded-md px-2 transition-colors duration-150 hover:bg-muted hover:text-foreground">
        {label}
        <Icon className={cn('size-3.5 transition-opacity duration-150', active ? 'opacity-100' : 'opacity-0')} aria-hidden />
      </button>
    </TableHead>
  )
}

function BoardCard({ record }: { record: Case }) {
  return (
    <Link to={`/cases/${record.id}`} className="surface lift block space-y-1.5 px-3 py-2.5">
      <span className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-primary">{record.case_ref}</span>
        <span className="text-xs text-muted-foreground">{record.dma_id.replace('DMA-', '')}</span>
      </span>
      <span className="line-clamp-2 block text-sm">{record.title}</span>
      <span className="block truncate text-xs text-muted-foreground">
        {record.owner}
        {record.sent_to ? ` → ${humanise(record.sent_to).toLowerCase()}` : ''}
      </span>
    </Link>
  )
}

export function Cases() {
  const { data, isLoading, error, refetch } = useCases()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [scope, setScope] = useState<Scope>('all')
  const [view, setView] = useState<'table' | 'board'>('table')
  const [sort, setSort] = useState<{ key: SortKey; dir: 'asc' | 'desc' }>({ key: 'updated_at', dir: 'desc' })
  const [page, setPage] = useState(1)

  const all = useMemo(() => data ?? [], [data])
  const counts = { all: all.length, open: all.filter((c) => c.is_open).length, closed: all.filter((c) => !c.is_open).length }
  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase()
    const filtered = all.filter(
      (c) =>
        (scope === 'all' || (scope === 'open') === c.is_open) &&
        (!needle || `${c.case_ref} ${c.dma_id} ${c.title} ${c.owner} ${c.sent_to ?? ''}`.toLowerCase().includes(needle)),
    )
    const order = (c: Case) => (sort.key === 'status' ? STAGES.indexOf(c.status as (typeof STAGES)[number]) : sort.key === 'case_ref' ? c.id : Date.parse(c.updated_at))
    return [...filtered].sort((a, b) => (order(a) - order(b)) * (sort.dir === 'asc' ? 1 : -1))
  }, [all, search, scope, sort])
  useEffect(() => setPage(1), [search, scope, sort])
  const pages = Math.ceil(rows.length / PAGE_SIZE)
  const visible = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
  const toggleSort = (key: SortKey) => setSort((s) => ({ key, dir: s.key === key && s.dir === 'desc' ? 'asc' : 'desc' }))
  const head = (key: SortKey, label: string) => <SortHead label={label} active={sort.key === key} dir={sort.key === key ? sort.dir : 'desc'} onClick={() => toggleSort(key)} />

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Cases</h1>
        <p className="text-sm text-muted-foreground">Who owns each investigation and where it stands.</p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <label className="relative min-w-0 flex-1 basis-56 md:max-w-xs">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search cases" className="pl-8" aria-label="Search cases" />
        </label>
        <Segmented
          label="Show"
          value={scope}
          onChange={setScope}
          options={(['all', 'open', 'closed'] as const).map((value) => ({ value, label: `${humanise(value)} ${counts[value]}` }))}
        />
        <div className="ml-auto">
          <Segmented
            label="View"
            value={view}
            onChange={setView}
            options={[
              { value: 'table', label: (<><Rows3 className="size-4" aria-hidden /> Table</>) },
              { value: 'board', label: (<><Columns3 className="size-4" aria-hidden /> Board</>) },
            ]}
          />
        </div>
      </div>

      {error ? (
        <ErrorNote error={error} retry={refetch} />
      ) : view === 'table' ? (
        <Card className="gap-0 overflow-hidden py-0">
          <Table className="min-w-[46rem]">
            <TableHeader className="bg-muted/50">
              <TableRow className="hover:bg-transparent">
                {head('case_ref', 'Case')}
                <TableHead>DMA</TableHead>
                {head('status', 'Status')}
                <TableHead>Owner</TableHead>
                <TableHead>Sent to</TableHead>
                <TableHead>Next step</TableHead>
                {head('updated_at', 'Updated')}
                <TableHead className="w-8" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading &&
                Array.from({ length: 3 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={8}>
                      <Skeleton className="h-7" />
                    </TableCell>
                  </TableRow>
                ))}
              {visible.map((c) => (
                <TableRow key={c.id} onClick={() => navigate(`/cases/${c.id}`)} className="group cursor-pointer">
                  <TableCell>
                    <Link to={`/cases/${c.id}`} onClick={(e) => e.stopPropagation()} className="hit inline-flex items-center font-medium text-primary">
                      {c.case_ref}
                    </Link>
                    <span className="block max-w-60 truncate text-xs text-muted-foreground">{c.title}</span>
                  </TableCell>
                  <TableCell>{c.dma_id}</TableCell>
                  <TableCell>
                    <StatusBadge status={c.status} />
                  </TableCell>
                  <TableCell>{c.owner}</TableCell>
                  <TableCell>{c.sent_to ? humanise(c.sent_to) : <span className="text-muted-foreground">Unassigned</span>}</TableCell>
                  <TableCell className="max-w-52 truncate">{nextStepLabel(c.next_step)}</TableCell>
                  <TableCell className="whitespace-nowrap text-muted-foreground">{localTime(c.updated_at)}</TableCell>
                  <TableCell>
                    <ChevronRight className="size-4 text-muted-foreground transition-transform duration-150 ease-ui group-hover:translate-x-[3px]" aria-hidden />
                  </TableCell>
                </TableRow>
              ))}
              {!isLoading && visible.length === 0 && (
                <TableRow className="hover:bg-transparent">
                  <TableCell colSpan={8}>
                    <Empty title={all.length ? 'No cases match' : 'No cases yet'}>
                      {all.length ? 'Clear the search or the filter.' : 'A coordinator opens a case from a DMA in the queue.'}
                    </Empty>
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
          <Pager page={page} pages={pages} onPage={setPage} />
        </Card>
      ) : (
        <ScrollArea className="w-full rounded-xl">
          <div className="flex gap-3 pb-3">
            {STAGES.filter((stage) => scope === 'all' || (scope === 'closed') === stage.startsWith('closed')).map((stage) => {
              const inStage = rows.filter((c) => c.status === stage)
              return (
                <section key={stage} className="w-64 shrink-0 rounded-xl bg-muted/70 p-2" aria-label={statusLabel(stage)}>
                  <header className="flex items-center justify-between px-1.5 pb-2 text-sm font-medium">
                    {statusLabel(stage)}
                    <Badge variant="secondary">{inStage.length}</Badge>
                  </header>
                  <div className="space-y-2">
                    {inStage.map((c) => (
                      <BoardCard key={c.id} record={c} />
                    ))}
                    {inStage.length === 0 && <p className="rounded-lg border border-dashed px-3 py-5 text-center text-xs text-muted-foreground">None</p>}
                  </div>
                </section>
              )
            })}
          </div>
          <ScrollBar orientation="horizontal" />
        </ScrollArea>
      )}
    </div>
  )
}
