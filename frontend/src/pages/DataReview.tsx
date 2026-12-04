// Pattern 1, List / Index: data that needs an analyst's eye. Three record types, one tab each.

import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, Search } from 'lucide-react'
import { useBatches, useRejections, useReviewReports } from '@/api/hooks'
import { useAuth } from '@/auth/AuthContext'
import { humanise, localTime, reasonLabel } from '@/lib/labels'
import { Empty, ErrorNote, Pager } from '@/components/bits'
import { UploadData } from '@/components/UploadData'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 10
const reasonText = reasonLabel

function Frame({ headings, children, page, pages, onPage, loading, empty }: {
  headings: string[]; children: ReactNode; page: number; pages: number; onPage: (page: number) => void; loading: boolean; empty: ReactNode
}) {
  return (
    <Card className="gap-0 overflow-hidden py-0">
      <Table className="min-w-[38rem]">
        <TableHeader className="bg-muted/50">
          <TableRow className="hover:bg-transparent">
            {headings.map((heading) => (
              <TableHead key={heading}>{heading}</TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {loading && (
            <TableRow>
              <TableCell colSpan={headings.length}>
                <Skeleton className="h-7" />
              </TableCell>
            </TableRow>
          )}
          {children}
          {!loading && empty && (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={headings.length}>{empty}</TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
      <Pager page={page} pages={pages} onPage={onPage} />
    </Card>
  )
}

export function DataReview() {
  const { can } = useAuth()
  const rejections = useRejections()
  const reports = useReviewReports()
  const batches = useBatches()
  const [tab, setTab] = useState('rejections')
  const [search, setSearch] = useState('')
  const [reason, setReason] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  useEffect(() => setPage(1), [tab, search, reason])
  const needle = search.trim().toLowerCase()
  const matches = (...parts: (string | number | null)[]) => !needle || parts.join(' ').toLowerCase().includes(needle)
  const slice = <T,>(rows: T[]) => rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  const reasonCounts = useMemo(() => {
    const counts = new Map<string, number>()
    for (const r of rejections.data ?? []) for (const code of r.reasons) counts.set(code, (counts.get(code) ?? 0) + 1)
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [rejections.data])
  const rejected = (rejections.data ?? []).filter((r) => (!reason || r.reasons.includes(reason)) && matches(r.entity, r.row_number, ...r.reasons.map(reasonText)))
  const unplaced = (reports.data?.reports ?? []).filter((r) => matches(r.report_id, r.reason, ...r.candidates))
  const loaded = (batches.data ?? []).filter((b) => matches(b.entity, b.source, b.filename))
  const error = rejections.error ?? reports.error ?? batches.error

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Data review</h1>
          <p className="text-sm text-muted-foreground">Rejected rows, reports that could not be placed, and what was loaded.</p>
        </div>
        {can('coordinator', 'analyst') && <UploadData />}
      </div>

      <Tabs value={tab} onValueChange={setTab} className="gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="max-w-full overflow-x-auto">
            <TabsList>
              <TabsTrigger value="rejections">
                Rejected rows <Badge variant={rejections.data?.length ? 'destructive' : 'secondary'}>{rejections.data?.length ?? 0}</Badge>
              </TabsTrigger>
              <TabsTrigger value="reports">
                Unplaced reports <Badge variant="secondary">{reports.data?.reports.length ?? 0}</Badge>
              </TabsTrigger>
              <TabsTrigger value="batches">
                Loads <Badge variant="secondary">{batches.data?.length ?? 0}</Badge>
              </TabsTrigger>
            </TabsList>
          </div>
          <label className="relative min-w-0 flex-1 basis-56 md:ml-auto md:max-w-xs md:flex-none md:basis-72">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search" className="pl-8" aria-label="Search" />
          </label>
        </div>

        {error && <ErrorNote error={error} retry={() => { rejections.refetch(); reports.refetch(); batches.refetch() }} />}

        <TabsContent value="rejections" className="space-y-3">
          {reasonCounts.length > 0 && (
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by reason">
              {reasonCounts.map(([code, count]) => (
                <button
                  key={code}
                  aria-pressed={reason === code}
                  onClick={() => setReason(reason === code ? null : code)}
                  className={cn(
                    'inline-flex min-h-8 items-center gap-1.5 rounded-full border px-3 text-xs font-medium transition-colors duration-150',
                    reason === code ? 'border-primary bg-primary text-primary-foreground' : 'bg-card text-muted-foreground hover:border-input hover:text-foreground',
                  )}
                >
                  {reasonText(code)} <span className="tabular-nums opacity-80">{count}</span>
                </button>
              ))}
            </div>
          )}
          <Frame
            headings={['', 'Received', 'Data type', 'Line', 'Why it was rejected']}
            page={page}
            pages={Math.ceil(rejected.length / PAGE_SIZE)}
            onPage={setPage}
            loading={rejections.isLoading}
            empty={rejected.length === 0 && <Empty title="No rejected rows">{rejections.data?.length ? 'Clear the search or the reason filter.' : 'Every row so far passed validation.'}</Empty>}
          >
            {slice(rejected).map((r) => {
              const key = `${r.batch_id}-${r.row_number}`
              const open = expanded === key
              return (
                <Fragment key={key}>
                  <TableRow onClick={() => setExpanded(open ? null : key)} className="cursor-pointer" aria-expanded={open}>
                    <TableCell className="w-8">
                      <ChevronRight className={cn('size-4 text-muted-foreground transition-transform duration-200 ease-ui', open && 'rotate-90')} aria-hidden />
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-muted-foreground">{localTime(r.created_at)}</TableCell>
                    <TableCell>{humanise(r.entity)}</TableCell>
                    <TableCell className="tabular-nums">{r.row_number}</TableCell>
                    <TableCell>
                      <span className="flex flex-wrap gap-1">
                        {r.reasons.map((code) => (
                          <Badge key={code} variant="outline" className="border-risk/30 bg-risk-soft text-risk">
                            {reasonText(code)}
                          </Badge>
                        ))}
                      </span>
                    </TableCell>
                  </TableRow>
                  {open && (
                    <TableRow className="bg-muted/40 hover:bg-muted/40">
                      <TableCell />
                      <TableCell colSpan={4}>
                        <dl className="enter-fade grid grid-cols-2 gap-x-4 gap-y-2 py-1 text-sm sm:grid-cols-3">
                          {Object.entries(r.row).map(([field, value]) => (
                            <div key={field} className="min-w-0">
                              <dt className="text-xs text-muted-foreground">{humanise(field)}</dt>
                              <dd className="truncate font-mono text-xs">{value === null || value === '' ? '—' : String(value)}</dd>
                            </div>
                          ))}
                        </dl>
                      </TableCell>
                    </TableRow>
                  )}
                </Fragment>
              )
            })}
          </Frame>
        </TabsContent>

        <TabsContent value="reports">
          <Frame
            headings={['Reported', 'Report', 'Problem', 'Possible DMAs']}
            page={page}
            pages={Math.ceil(unplaced.length / PAGE_SIZE)}
            onPage={setPage}
            loading={reports.isLoading}
            empty={unplaced.length === 0 && <Empty title="No unplaced reports">Every report in the current window matched one DMA.</Empty>}
          >
            {slice(unplaced).map((r) => (
              <TableRow key={r.report_id}>
                <TableCell className="whitespace-nowrap text-muted-foreground">{localTime(r.ts)}</TableCell>
                <TableCell className="font-medium">{r.report_id}</TableCell>
                <TableCell>
                  <Badge variant="outline" className="border-warn/30 bg-warn-soft text-warn">
                    {r.reason === 'ambiguous' ? 'Matches several DMAs' : 'Place not recognised'}
                  </Badge>
                </TableCell>
                <TableCell>
                  <span className="flex flex-wrap gap-1">
                    {r.candidates.map((dma) => (
                      <Link key={dma} to={`/dma/${dma}`} className="hit inline-flex items-center">
                        <Badge variant="secondary" className="transition-colors duration-150 hover:bg-accent">
                          {dma}
                        </Badge>
                      </Link>
                    ))}
                    {r.candidates.length === 0 && <span className="text-muted-foreground">None</span>}
                  </span>
                </TableCell>
              </TableRow>
            ))}
          </Frame>
        </TabsContent>

        <TabsContent value="batches">
          <Frame
            headings={['Loaded', 'Data type', 'Source', 'Accepted', 'Already loaded', 'Rejected']}
            page={page}
            pages={Math.ceil(loaded.length / PAGE_SIZE)}
            onPage={setPage}
            loading={batches.isLoading}
            empty={loaded.length === 0 && <Empty title="Nothing loaded yet" />}
          >
            {slice(loaded).map((b) => (
              <TableRow key={b.batch_id}>
                <TableCell className="whitespace-nowrap text-muted-foreground">{localTime(b.created_at)}</TableCell>
                <TableCell>
                  {humanise(b.entity)}
                  {b.filename && <span className="block max-w-56 truncate text-xs text-muted-foreground">{b.filename}</span>}
                </TableCell>
                <TableCell>{humanise(b.source)}</TableCell>
                <TableCell className="tabular-nums">{b.accepted}</TableCell>
                <TableCell className="tabular-nums text-muted-foreground">{b.skipped_duplicate}</TableCell>
                <TableCell>{b.rejected > 0 ? <Badge variant="destructive">{b.rejected}</Badge> : <span className="tabular-nums text-muted-foreground">0</span>}</TableCell>
              </TableRow>
            ))}
          </Frame>
        </TabsContent>
      </Tabs>
    </div>
  )
}
