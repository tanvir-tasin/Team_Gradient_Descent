import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { useAddNote, useCaseAction, useCreateCase, useCrewPlan } from '@/api/hooks'
import type { Case } from '@/api/types'
import { ACTION, FALSE_POSITIVE_REASONS } from '@/lib/labels'
import { ErrorNote, Segmented } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

function CrewSelect({ value, onChange, optional }: { value: string; onChange: (value: string) => void; optional?: boolean }) {
  const crews = useCrewPlan()
  const available = crews.data?.available_crews ?? []
  return (
    <div className="space-y-1.5">
      <Label htmlFor="crew">Send to crew{optional ? ' (optional)' : ''}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id="crew" className="w-full">
          <SelectValue placeholder={available.length ? 'Choose a crew' : 'No crew is on shift'} />
        </SelectTrigger>
        <SelectContent>
          {optional && <SelectItem value="none">Decide later</SelectItem>}
          {available.map((crew) => (
            <SelectItem key={crew.crew_id} value={crew.crew_id}>
              {crew.crew_name} ({crew.crew_type.replaceAll('_', ' ')})
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

function NoteField({ value, onChange, required, hint }: { value: string; onChange: (value: string) => void; required: boolean; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor="note">Note{required ? '' : ' (optional)'}</Label>
      <Textarea id="note" value={value} onChange={(e) => onChange(e.target.value)} rows={3} maxLength={2000} />
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}

/** Buttons for every action the signed-in role may take on this case, each with its dialog. */
export function CaseActions({ record, reviewRequired = false }: { record: Case; reviewRequired?: boolean }) {
  const [action, setAction] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [crew, setCrew] = useState('')
  const [reason, setReason] = useState('')
  const [adding, setAdding] = useState(false)
  const [kind, setKind] = useState<'note' | 'field_update' | 'signal_validation'>('note')
  const act = useCaseAction(record.id)
  const addNote = useAddNote(record.id)
  const spec = action ? ACTION[action] : null

  const close = () => {
    setAction(null)
    setAdding(false)
    setNote('')
    setCrew('')
    setReason('')
    act.reset()
    addNote.reset()
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (adding) {
      addNote.mutate({ note, kind }, { onSuccess: close })
      return
    }
    if (!action) return
    act.mutate(
      { action, version: record.version, note: note || undefined, crew_id: crew || undefined, reason_code: reason || undefined },
      { onSuccess: close },
    )
  }
  // The step that moves the case forward comes first and is the highlighted one.
  const ORDER = ['acknowledge', 'start', 'resolve', 'close', 'assign', 'escalate', 'false_positive']
  const actions = [...record.available_actions].sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b))
  const label = (name: string) =>
    name === 'assign' && record.sent_to ? 'Reassign crew' : (ACTION[name]?.label ?? name)
  const simple = (name: string) => !ACTION[name]?.needsNote && !ACTION[name]?.needsCrew && !ACTION[name]?.needsReason

  return (
    <>
      <div className="flex flex-wrap gap-2">
        {actions.map((name) => (
          <Button
            key={name}
            size="sm"
            variant={name === actions[0] && !ACTION[name]?.danger ? 'default' : 'outline'}
            disabled={act.isPending}
            onClick={() =>
              simple(name)
                ? act.mutate({ action: name, version: record.version }, { onError: (error) => toast.error(error.message) })
                : setAction(name)
            }
          >
            {label(name)}
          </Button>
        ))}
        <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>
          Add note
        </Button>
      </div>

      <Dialog open={Boolean(action) || adding} onOpenChange={(open) => !open && close()}>
        <DialogContent>
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>
                {adding ? 'Add note' : action ? label(action) : ''} · {record.case_ref}
              </DialogTitle>
              <DialogDescription>
                Recorded in the audit trail under your name.
              </DialogDescription>
            </DialogHeader>
            {adding && (
              <Segmented
                label="Kind of note"
                value={kind}
                onChange={setKind}
                options={[
                  { value: 'note', label: 'Note' },
                  { value: 'field_update', label: 'Field update' },
                  { value: 'signal_validation', label: 'Signal check' },
                ]}
              />
            )}
            {spec?.needsCrew && <CrewSelect value={crew} onChange={setCrew} />}
            {spec?.needsReason && (
              <div className="space-y-1.5">
                <Label htmlFor="reason">Reason</Label>
                <Select value={reason} onValueChange={setReason}>
                  <SelectTrigger id="reason" className="w-full">
                    <SelectValue placeholder="Choose a reason" />
                  </SelectTrigger>
                  <SelectContent>
                    {Object.entries(FALSE_POSITIVE_REASONS).map(([code, label]) => (
                      <SelectItem key={code} value={code}>
                        {label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
            <NoteField
              value={note}
              onChange={setNote}
              required={adding || Boolean(spec?.needsNote) || (Boolean(spec?.needsCrew) && reviewRequired)}
              hint={
                spec?.needsCrew && reviewRequired
                  ? 'Marked for review: say what you checked.'
                  : undefined
              }
            />
            {(act.error || addNote.error) && <ErrorNote error={act.error ?? addNote.error} />}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={close}>
                Cancel
              </Button>
              <Button type="submit" disabled={act.isPending || addNote.isPending}>
                {adding ? 'Add note' : action ? label(action) : ''}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}

/** Opens a case from a queue item. A review-required item needs a note first. */
export function OpenCaseButton({ dmaId, reviewRequired }: { dmaId: string; reviewRequired: boolean }) {
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [crew, setCrew] = useState('none')
  const create = useCreateCase()
  const close = () => {
    setOpen(false)
    setNote('')
    setCrew('none')
    create.reset()
  }
  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)}>
        Open case
      </Button>
      <Dialog open={open} onOpenChange={(next) => (next ? setOpen(true) : close())}>
        <DialogContent>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              create.mutate(
                { dma_id: dmaId, note: note || undefined, crew_id: crew === 'none' ? undefined : crew },
                { onSuccess: close },
              )
            }}
          >
            <DialogHeader>
              <DialogTitle>Open case · {dmaId}</DialogTitle>
              <DialogDescription>You become the owner.</DialogDescription>
            </DialogHeader>
            <CrewSelect value={crew} onChange={setCrew} optional />
            <NoteField
              value={note}
              onChange={setNote}
              required={reviewRequired}
              hint={reviewRequired ? 'Marked for review: say what you checked.' : undefined}
            />
            {create.error && <ErrorNote error={create.error} />}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={close}>
                Cancel
              </Button>
              <Button type="submit" disabled={create.isPending}>
                Open case
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}
