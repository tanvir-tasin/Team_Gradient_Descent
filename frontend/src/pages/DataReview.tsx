// Pattern 1, List / Index: data that needs an analyst's eye.

import { useEffect, useMemo, useState } from 'react'
import { Search } from 'lucide-react'
import { useRejections, useReviewReports } from '@/api/hooks'
import { useAuth } from '@/auth/AuthContext'
import { UploadData } from '@/components/UploadData'
import { humanise, localTime } from '@/lib/labels'
import { Empty, ErrorNote, Pager, Segmented } from '@/components/bits'
import { Input } from '@/components/ui/input'

const PAGE_SIZE = 10
type Kind = 'rejections' | 'reports'

export function DataReview() {
  const { can } = useAuth()
  const [kind, setKind] = useState<Kind>('rejections')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const rejections = useRejections()
  const reports = useReviewReports()
  const active = kind === 'rejections' ? rejections : reports

  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase()
    const all: { key: string; cells: string[] }[] =
      kind === 'rejections'
        ? (rejections.data ?? []).map((r) => ({
            key: `${r.batch_id}-${r.row_number}`,
            cells: [localTime(r.created_at), humanise(r.entity), `Line ${r.row_number}`, r.reasons.map((x) => humanise(x.replace(':', ' in '))).join('; ')],
          }))
        : (reports.data?.reports ?? []).map((r) => ({
            key: r.report_id,
            cells: [localTime(r.ts), r.report_id, r.reason === 'ambiguous' ? 'Place matches several DMAs' : 'Place not recognised', r.candidates.join(', ') || '—'],
          }))
    return all.filter((row) => !needle || row.cells.join(' ').toLowerCase().includes(needle))
  }, [kind, search, rejections.data, reports.data])
  useEffect(() => setPage(1), [kind, search])
  const pages = Math.ceil(rows.length / PAGE_SIZE)
  const headings = kind === 'rejections' ? ['Received', 'Data type', 'Position', 'Why it was rejected'] : ['Reported', 'Report', 'Problem', 'Possible DMAs']

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
        <h1 className="text-2xl font-semibold tracking-tight">Data review</h1>
        <p className="text-sm text-muted-foreground">
          Rejected rows and reports that could not be placed in one DMA.
        </p>
        </div>
        {can('coordinator', 'analyst') && <UploadData />}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <label className="relative min-w-0 flex-1 basis-56 md:max-w-xs">
          <span className="sr-only md:not-sr-only md:mb-1 md:block md:text-xs md:text-muted-foreground">Search</span>
          <Search className="pointer-events-none absolute bottom-2.5 left-2.5 size-4 text-muted-foreground" aria-hidden />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Reason, type or id" className="pl-8" aria-label="Search" />
        </label>
        <div className="md:ml-auto">
          <Segmented
            label="Record type"
            value={kind}
            onChange={setKind}
            options={[
              { value: 'rejections', label: `Rejected rows${rejections.data ? ` (${rejections.data.length})` : ''}` },
              { value: 'reports', label: `Unplaced reports${reports.data ? ` (${reports.data.reports.length})` : ''}` },
            ]}
          />
        </div>
      </div>
      {active.error ? (
        <ErrorNote error={active.error} retry={active.refetch} />
      ) : (
        <div className="surface overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-sm">
              <thead className="bg-muted text-left text-xs text-muted-foreground">
                <tr>
                  {headings.map((heading) => (
                    <th key={heading} className="px-3 py-2 font-medium">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((row) => (
                  <tr key={row.key} className="border-t align-top transition-colors duration-150 hover:bg-muted/60">
                    {row.cells.map((cell, index) => (
                      <td key={index} className="px-3 py-2">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
                {!active.isLoading && rows.length === 0 && (
                  <tr className="border-t">
                    <td colSpan={4}>
                      <Empty title={kind === 'rejections' ? 'No rejected rows' : 'No unplaced reports'}>
                        {kind === 'rejections'
                          ? 'Every row ingested so far passed validation. Rejected rows appear here with the reason.'
                          : 'Every report in the current window was matched to one DMA.'}
                      </Empty>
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
