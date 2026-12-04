// Pattern 1, List / Index: scan and manage cases.

import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search } from 'lucide-react'
import { useCases } from '@/api/hooks'
import { humanise, localTime, nextStepLabel } from '@/lib/labels'
import { Empty, ErrorNote, Pager, StatusBadge } from '@/components/bits'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'

const PAGE_SIZE = 10

export function Cases() {
  const { data, isLoading, error, refetch } = useCases()
  const [search, setSearch] = useState('')
  const [openOnly, setOpenOnly] = useState(false)
  const [page, setPage] = useState(1)

  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return (data ?? []).filter(
      (c) => (!openOnly || c.is_open) && (!needle || `${c.case_ref} ${c.dma_id} ${c.title} ${c.owner}`.toLowerCase().includes(needle)),
    )
  }, [data, search, openOnly])
  const pages = Math.ceil(rows.length / PAGE_SIZE)
  useEffect(() => setPage(1), [search, openOnly])
  const visible = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Cases</h1>
        <p className="text-sm text-muted-foreground">Who owns each investigation and where it stands.</p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <label className="relative min-w-0 flex-1 basis-56 md:max-w-xs">
          <span className="sr-only md:not-sr-only md:mb-1 md:block md:text-xs md:text-muted-foreground">Search cases</span>
          <Search className="pointer-events-none absolute bottom-2.5 left-2.5 size-4 text-muted-foreground" aria-hidden />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Case, DMA or owner" className="pl-8" aria-label="Search cases" />
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <Switch checked={openOnly} onCheckedChange={setOpenOnly} /> Open cases only
        </label>
      </div>
      {error ? (
        <ErrorNote error={error} retry={refetch} />
      ) : (
        <div className="overflow-hidden rounded-lg border bg-card">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-sm">
              <thead className="sticky top-0 bg-muted text-left text-xs text-muted-foreground">
                <tr>
                  {['Case', 'DMA', 'Status', 'Owner', 'Sent to', 'Next step', 'Updated'].map((heading) => (
                    <th key={heading} className="px-3 py-2 font-medium">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {isLoading &&
                  Array.from({ length: 3 }, (_, i) => (
                    <tr key={i} className="border-t">
                      <td colSpan={7} className="px-3 py-2">
                        <Skeleton className="h-6" />
                      </td>
                    </tr>
                  ))}
                {visible.map((c) => (
                  <tr key={c.id} className="border-t">
                    <td className="px-3 py-2">
                      <Link to={`/cases/${c.id}`} className="hit inline-flex items-center font-medium text-primary underline-offset-2 hover:underline">
                        {c.case_ref}
                      </Link>
                      <span className="block max-w-56 truncate text-xs text-muted-foreground">{c.title}</span>
                    </td>
                    <td className="px-3 py-2">{c.dma_id}</td>
                    <td className="px-3 py-2">
                      <StatusBadge status={c.status} />
                    </td>
                    <td className="px-3 py-2">{c.owner}</td>
                    <td className="px-3 py-2">{c.sent_to ? humanise(c.sent_to) : '—'}</td>
                    <td className="px-3 py-2">{nextStepLabel(c.next_step)}</td>
                    <td className="px-3 py-2 whitespace-nowrap">{localTime(c.updated_at)}</td>
                  </tr>
                ))}
                {!isLoading && visible.length === 0 && (
                  <tr className="border-t">
                    <td colSpan={7}>
                      <Empty title={data?.length ? 'No cases match' : 'No cases yet'}>
                        {data?.length
                          ? 'Clear the search or the filter to see every case.'
                          : 'A coordinator opens a case from a DMA in the priority queue.'}
                      </Empty>
                      {!data?.length && (
                        <p className="pb-6 text-center text-sm">
                          <Link to="/" className="text-primary underline-offset-2 hover:underline">
                            Go to the priority queue
                          </Link>
                        </p>
                      )}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <Pager page={page} pages={pages} onPage={setPage} />
        </div>
      )}
    </div>
  )
}
