// Pattern 5, Settings / Configuration: admin controls for the demo. Scenario replays show what
// they changed, switches save at once, and the reset sits last behind a named confirmation.

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Check, Copy, FileWarning, LoaderCircle, Play, RotateCcw, ServerCrash } from 'lucide-react'
import {
  useFaults, useQueue, useReplay, useReset, useRunInvalidIngest, useScenarios, useSetFaults, type ReplayResult,
} from '@/api/hooks'
import { assessmentLabel, localTime } from '@/lib/labels'
import { BandBadge, DegradedBadge, ErrorNote, ReviewBadge } from '@/components/bits'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'

const ROLES = [
  ['temporal', 'Flow readings'],
  ['hydraulic', 'Pressure and work orders'],
  ['citizen', 'Citizen reports'],
  ['impact', 'Impact'],
] as const
const SECTIONS = [
  ['scenarios', 'Scenarios'],
  ['resilience', 'Resilience'],
  ['reset', 'Reset'],
] as const
const OUTAGES = [
  ['Model service', 'make demo-intelligence-down', 'make demo-intelligence-up'],
  ['Database', 'make demo-db-down', 'make demo-db-up'],
] as const
// The judge picks one of these two for the live replay.
const LIVE = new Set(['b', 'c'])

/** Copies a terminal command; the icon turns to a tick for a moment to confirm. */
function CopyCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(command)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false) // clipboard blocked: the command is still on screen to type
    }
  }
  return (
    <button
      onClick={copy}
      aria-label={`Copy command: ${command}`}
      className="group inline-flex min-h-9 max-w-full items-center gap-2 rounded-lg border bg-muted/60 px-2.5 py-1 font-mono text-xs transition-colors duration-150 hover:border-input hover:bg-muted"
    >
      <span className="truncate">{command}</span>
      {copied ? <Check className="size-3.5 shrink-0 text-ok" aria-hidden /> : <Copy className="size-3.5 shrink-0 text-muted-foreground group-hover:text-foreground" aria-hidden />}
    </button>
  )
}

function Result({ result }: { result: ReplayResult }) {
  return (
    <Card className="enter gap-0 overflow-hidden border-primary/30 py-0">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-accent/50 px-4 py-2.5">
        <p className="text-sm font-medium">
          Replayed {result.scenarios.join(' + ').toUpperCase()}
          <span className="font-normal text-muted-foreground"> · data as of {localTime(result.as_of)}</span>
        </p>
        <Button asChild size="sm">
          <Link to="/">
            Open the queue <ArrowRight aria-hidden />
          </Link>
        </Button>
      </div>
      <Table className="min-w-[34rem]">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead>Rank</TableHead>
            <TableHead>DMA</TableHead>
            <TableHead>Assessment</TableHead>
            <TableHead>Confidence</TableHead>
            <TableHead>Flags</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {result.watch.map((row) => (
            <TableRow key={row.dma_id}>
              <TableCell className="font-semibold tabular-nums">#{row.rank}</TableCell>
              <TableCell>
                <Link to={`/dma/${row.dma_id}`} className="link-draw font-medium text-primary">
                  {row.dma_id}
                </Link>
              </TableCell>
              <TableCell>{assessmentLabel(row.assessment)}</TableCell>
              <TableCell>
                <BandBadge band={row.confidence_band} value={row.confidence} />
              </TableCell>
              <TableCell>
                <span className="flex flex-wrap gap-1">
                  {row.review_required && <ReviewBadge />}
                  {row.degraded && <DegradedBadge />}
                  {!row.review_required && !row.degraded && <span className="text-muted-foreground">None</span>}
                </span>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {result.steps.some((s) => s.case_closed) && (
        <p className="border-t px-4 py-2 text-sm text-muted-foreground">
          Closed with the work order: {result.steps.map((s) => s.case_closed).filter(Boolean).join(', ')}
        </p>
      )}
    </Card>
  )
}

export function Demo() {
  const scenarios = useScenarios()
  const faults = useFaults()
  const queue = useQueue()
  const replay = useReplay()
  const reset = useReset()
  const setFaults = useSetFaults()
  const invalid = useRunInvalidIngest()
  const [confirming, setConfirming] = useState(false)
  const [running, setRunning] = useState<string | null>(null)
  const [result, setResult] = useState<ReplayResult | null>(null)
  const current = faults.data ?? { disabled_roles: [], force_fallback: false }
  const activeFaults = current.disabled_roles.length + (current.force_fallback ? 1 : 0)

  const run = (ids: string[]) => {
    const key = ids.join('+')
    setRunning(key)
    replay.mutate(ids, { onSuccess: setResult, onSettled: () => setRunning(null) })
  }
  const toggleRole = (role: string, off: boolean) =>
    setFaults.mutate({ ...current, disabled_roles: off ? [...current.disabled_roles, role] : current.disabled_roles.filter((r) => r !== role) })
  const replayButton = (ids: string[], label: string, primary = false) => {
    const busy = running === ids.join('+')
    return (
      <Button size="sm" variant={primary ? 'default' : 'outline'} disabled={replay.isPending} onClick={() => run(ids)}>
        {busy ? <LoaderCircle className="animate-spin" aria-hidden /> : <Play aria-hidden />} {label}
      </Button>
    )
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Demo controls</h1>
          <p className="text-sm text-muted-foreground">Replay scenarios and show how the system degrades.</p>
        </div>
        {queue.data && (
          <div className="flex flex-wrap gap-1.5">
            <Badge variant="outline">Data as of {localTime(queue.data.as_of)}</Badge>
            <Badge variant={queue.data.ranker === 'fallback' ? 'destructive' : 'secondary'}>Ranker: {queue.data.ranker}</Badge>
            <Badge variant={queue.data.global_ingest_status === 'ok' ? 'secondary' : 'destructive'}>Ingest: {queue.data.global_ingest_status}</Badge>
            {activeFaults > 0 && <Badge variant="destructive">{activeFaults} fault {activeFaults === 1 ? 'switch' : 'switches'} on</Badge>}
          </div>
        )}
      </div>

      <div className="grid gap-6 md:grid-cols-[10rem_minmax(0,1fr)]">
        <nav aria-label="Sections" className="flex flex-row flex-wrap gap-1 md:sticky md:top-20 md:flex-col md:self-start">
          {SECTIONS.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="hit flex items-center rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground">
              {label}
            </a>
          ))}
        </nav>

        <div className="min-w-0 space-y-10">
          <section id="scenarios" className="scroll-mt-20 space-y-4">
            <h2 className="text-base font-semibold">Scenarios</h2>
            {replay.error && <ErrorNote error={replay.error} />}
            {result && <Result result={result} />}

            {scenarios.isLoading && <Skeleton className="h-48" />}
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {(scenarios.data ?? []).map((s) => (
                <Card key={s.id} className={cn('gap-3 py-4', LIVE.has(s.id) && 'border-primary/40')}>
                  <CardHeader className="px-4">
                    <CardTitle className="flex items-center gap-2 text-sm">
                      <span className={cn('grid size-7 place-items-center rounded-lg text-sm font-semibold', LIVE.has(s.id) ? 'bg-primary text-primary-foreground' : 'bg-accent text-accent-foreground')}>
                        {s.id.toUpperCase()}
                      </span>
                      {s.title}
                    </CardTitle>
                    {LIVE.has(s.id) && (
                      <CardAction>
                        <Badge>Live demo</Badge>
                      </CardAction>
                    )}
                  </CardHeader>
                  <CardContent className="flex flex-1 flex-col gap-3 px-4">
                    <p className="text-sm text-muted-foreground">{s.expected_behaviour}</p>
                    <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
                      <span className="flex flex-wrap gap-1">
                        {s.watch.map((dma) => (
                          <Badge key={dma} variant="secondary">
                            {dma.replace('DMA-', '')}
                          </Badge>
                        ))}
                      </span>
                      {replayButton([s.id], `Replay ${s.id.toUpperCase()}`)}
                    </div>
                  </CardContent>
                </Card>
              ))}
              <Card className="gap-3 border-primary/40 bg-accent/30 py-4">
                <CardHeader className="px-4">
                  <CardTitle className="text-sm">B and C together</CardTitle>
                  <CardAction>
                    <Badge>Tie-break</Badge>
                  </CardAction>
                </CardHeader>
                <CardContent className="flex flex-1 flex-col gap-3 px-4">
                  <p className="text-sm text-muted-foreground">Report flood and stale feeds on one baseline.</p>
                  <div className="mt-auto flex justify-end">{replayButton(['b', 'c'], 'Replay B and C', true)}</div>
                </CardContent>
              </Card>
            </div>
          </section>

          <section id="resilience" className="scroll-mt-20 space-y-4">
            <h2 className="text-base font-semibold">Resilience</h2>
            {(faults.error || setFaults.error) && <ErrorNote error={faults.error ?? setFaults.error} />}
            <div className="grid gap-4 lg:grid-cols-2">
              <Card className="gap-0 pb-0">
                <CardHeader className="pb-3">
                  <CardTitle>Fault switches</CardTitle>
                  <CardDescription>Apply at once</CardDescription>
                  {activeFaults > 0 && (
                    <CardAction>
                      <Button variant="ghost" size="sm" disabled={setFaults.isPending} onClick={() => setFaults.mutate({ disabled_roles: [], force_fallback: false })}>
                        Clear all
                      </Button>
                    </CardAction>
                  )}
                </CardHeader>
                <CardContent className="border-t px-0">
                  <div className="divide-y">
                    {ROLES.map(([role, label]) => (
                      <label key={role} className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-4 py-2 text-sm transition-colors duration-150 hover:bg-muted/60">
                        <span>Switch off {label.toLowerCase()} role</span>
                        <Switch checked={current.disabled_roles.includes(role)} disabled={setFaults.isPending} onCheckedChange={(off) => toggleRole(role, off)} />
                      </label>
                    ))}
                    <label className="flex min-h-12 cursor-pointer items-center justify-between gap-3 bg-risk-soft/40 px-4 py-2 text-sm transition-colors duration-150 hover:bg-risk-soft/70">
                      <span className="flex items-center gap-2">
                        <ServerCrash className="size-4 text-risk" aria-hidden /> Force the fallback ranker
                      </span>
                      <Switch checked={current.force_fallback} disabled={setFaults.isPending} onCheckedChange={(on) => setFaults.mutate({ ...current, force_fallback: on })} />
                    </label>
                  </div>
                </CardContent>
              </Card>

              <div className="space-y-4">
                <Card className="gap-3">
                  <CardHeader>
                    <CardTitle>Real outages</CardTitle>
                    <CardDescription>Run in a terminal; the queue reacts within seconds</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <ul className="space-y-3">
                      {OUTAGES.map(([name, down, up]) => (
                        <li key={name} className="space-y-1.5">
                          <p className="text-sm font-medium">{name}</p>
                          <div className="flex flex-wrap gap-2">
                            <CopyCommand command={down} />
                            <CopyCommand command={up} />
                          </div>
                        </li>
                      ))}
                    </ul>
                  </CardContent>
                </Card>

                <Card className="gap-3">
                  <CardHeader>
                    <CardTitle>Invalid ingest</CardTitle>
                    <CardDescription>The organizers' six bad rows</CardDescription>
                    <CardAction>
                      <Button variant="outline" size="sm" disabled={invalid.isPending} onClick={() => invalid.mutate()}>
                        {invalid.isPending ? <LoaderCircle className="animate-spin" aria-hidden /> : <FileWarning aria-hidden />} Run invalid ingest
                      </Button>
                    </CardAction>
                  </CardHeader>
                  {invalid.data && (
                    <CardContent className="enter-fade flex flex-wrap items-center gap-2 text-sm">
                      <Badge variant="destructive">{invalid.data.rejected} rejected</Badge>
                      <Badge variant="secondary">{invalid.data.accepted} accepted</Badge>
                      <Link to="/data" className="link-draw font-medium text-primary">
                        See the rejection log
                      </Link>
                    </CardContent>
                  )}
                </Card>
              </div>
            </div>
          </section>

          <section id="reset" className="scroll-mt-20 border-t pt-6">
            <Card className="border-destructive/30">
              <CardHeader>
                <CardTitle className="text-destructive">Reset to baseline</CardTitle>
                <CardDescription>Deletes ingested data, cases and rankings, then reloads the starter data.</CardDescription>
                <CardAction>
                  <Button variant="destructive" size="sm" onClick={() => setConfirming(true)}>
                    <RotateCcw aria-hidden /> Reset to baseline
                  </Button>
                </CardAction>
              </CardHeader>
              {reset.error && (
                <CardContent>
                  <ErrorNote error={reset.error} />
                </CardContent>
              )}
            </Card>
          </section>
        </div>
      </div>

      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reset to baseline?</DialogTitle>
            <DialogDescription>This deletes every case, ranking and ingested row and reloads the starter data. It cannot be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirming(false)}>
              Keep current data
            </Button>
            <Button
              variant="destructive"
              disabled={reset.isPending}
              onClick={() => reset.mutate(undefined, { onSuccess: () => { setConfirming(false); setResult(null) } })}
            >
              Delete and reset
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
