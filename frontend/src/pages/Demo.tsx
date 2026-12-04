// Pattern 5, Settings / Configuration: admin controls for the demo. Switches save at once;
// the reset sits last, apart, behind a named confirmation.

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useFaults, useReplay, useReset, useRunInvalidIngest, useScenarios, useSetFaults } from '@/api/hooks'
import { humanise } from '@/lib/labels'
import { ErrorNote, Notice } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'

const ROLES = [
  ['temporal', 'Flow readings'],
  ['hydraulic', 'Pressure and work orders'],
  ['citizen', 'Citizen reports'],
  ['impact', 'Impact'],
] as const
const SECTIONS = [
  ['scenarios', 'Scenario replay'],
  ['ingest', 'Invalid ingest'],
  ['faults', 'Fault switches'],
  ['reset', 'Reset'],
] as const

export function Demo() {
  const scenarios = useScenarios()
  const faults = useFaults()
  const replay = useReplay()
  const reset = useReset()
  const setFaults = useSetFaults()
  const invalid = useRunInvalidIngest()
  const [confirming, setConfirming] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const current = faults.data ?? { disabled_roles: [], force_fallback: false }

  const run = (ids: string[]) => {
    setDone(null)
    replay.mutate(ids, { onSuccess: () => setDone(ids.join(' and ').toUpperCase()) })
  }
  const toggleRole = (role: string, off: boolean) =>
    setFaults.mutate({
      ...current,
      disabled_roles: off ? [...current.disabled_roles, role] : current.disabled_roles.filter((r) => r !== role),
    })

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Demo controls</h1>
        <p className="text-sm text-muted-foreground">Replay scenarios and switch parts off to show how the system degrades.</p>
      </div>
      <div className="grid gap-6 md:grid-cols-[12rem_minmax(0,1fr)]">
        <nav aria-label="Sections" className="flex flex-row flex-wrap gap-1 md:sticky md:top-20 md:flex-col md:self-start">
          {SECTIONS.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="hit flex items-center rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground">
              {label}
            </a>
          ))}
        </nav>
        <div className="max-w-2xl space-y-10">
          <section id="scenarios" className="scroll-mt-20 space-y-3">
            <h2 className="text-base font-semibold">Scenario replay</h2>
            {done && (
              <Notice>
                Replayed {done}.{' '}
                <Link to="/" className="link-draw font-medium text-primary">
                  Open the queue
                </Link>
              </Notice>
            )}
            {replay.error && <ErrorNote error={replay.error} />}
            {scenarios.isLoading && <Skeleton className="h-40" />}
            <ul className="surface divide-y overflow-hidden">
              {(scenarios.data ?? []).map((s) => (
                <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 transition-colors duration-150 hover:bg-muted/60">
                  <div className="min-w-0 flex-1 basis-64">
                    <p className="text-sm font-medium">
                      {s.id.toUpperCase()} · {s.title}
                    </p>
                    <p className="truncate text-sm text-muted-foreground" title={s.expected_behaviour}>
                      {s.condition}
                    </p>
                  </div>
                  <Button variant="outline" size="sm" disabled={replay.isPending} onClick={() => run([s.id])}>
                    Replay {s.id.toUpperCase()}
                  </Button>
                </li>
              ))}
              <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0 flex-1 basis-64">
                  <p className="text-sm font-medium">B and C together</p>
                </div>
                <Button size="sm" disabled={replay.isPending} onClick={() => run(['b', 'c'])}>
                  Replay B and C
                </Button>
              </li>
            </ul>
          </section>

          <section id="ingest" className="scroll-mt-20 space-y-3">
            <h2 className="text-base font-semibold">Invalid ingest</h2>
            <div className="surface flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <p className="min-w-0 flex-1 basis-64 text-sm">
                Load the organizers' six bad rows.{' '}
                <Link to="/data" className="link-draw font-medium text-primary">
                  See the rejection log
                </Link>
              </p>
              <Button variant="outline" size="sm" disabled={invalid.isPending} onClick={() => invalid.mutate()}>
                Run invalid ingest
              </Button>
            </div>
          </section>

          <section id="faults" className="scroll-mt-20 space-y-3">
            <h2 className="text-base font-semibold">Fault switches</h2>
            {(faults.error || setFaults.error) && <ErrorNote error={faults.error ?? setFaults.error} />}
            <div className="surface divide-y overflow-hidden">
              {ROLES.map(([role, label]) => (
                <label key={role} className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-4 py-2 text-sm transition-colors duration-150 hover:bg-muted/60">
                  <span>
                    Switch off: {label}
                  </span>
                  <Switch checked={current.disabled_roles.includes(role)} disabled={setFaults.isPending} onCheckedChange={(off) => toggleRole(role, off)} />
                </label>
              ))}
              <label className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-4 py-2 text-sm transition-colors duration-150 hover:bg-muted/60">
                <span>
                  Force the fallback ranker
                </span>
                <Switch checked={current.force_fallback} disabled={setFaults.isPending} onCheckedChange={(on) => setFaults.mutate({ ...current, force_fallback: on })} />
              </label>
            </div>
            {current.disabled_roles.length > 0 && (
              <p className="text-sm text-muted-foreground">Switched off now: {current.disabled_roles.map(humanise).join(', ')}.</p>
            )}
          </section>

          <section id="reset" className="scroll-mt-20 space-y-3 border-t pt-6">
            <h2 className="text-base font-semibold text-destructive">Reset</h2>
            <p className="text-sm text-muted-foreground">
              Deletes ingested data, cases and rankings, then reloads the starter data.
            </p>
            {reset.error && <ErrorNote error={reset.error} />}
            <Button variant="destructive" onClick={() => setConfirming(true)}>
              Reset to baseline
            </Button>
          </section>
        </div>
      </div>

      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reset to baseline?</DialogTitle>
            <DialogDescription>
              This deletes every case, ranking and ingested row and reloads the starter data. It cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirming(false)}>
              Keep current data
            </Button>
            <Button
              variant="destructive"
              disabled={reset.isPending}
              onClick={() => reset.mutate(undefined, { onSuccess: () => { setConfirming(false); setDone(null) } })}
            >
              Delete and reset
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
