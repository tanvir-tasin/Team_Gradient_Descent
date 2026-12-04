import { useState, type FormEvent } from 'react'
import { Upload } from 'lucide-react'
import { useUpload } from '@/api/hooks'
import { ErrorNote } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const ENTITIES = [
  ['dma_metrics', 'DMA metrics'],
  ['citizen_reports', 'Citizen reports'],
  ['work_orders', 'Work orders'],
  ['pressure_events', 'Pressure events'],
] as const

/** Load a CSV for one data type. Every row is validated; bad rows go to the rejection log. */
export function UploadData() {
  const [open, setOpen] = useState(false)
  const [entity, setEntity] = useState<string>('dma_metrics')
  const [file, setFile] = useState<File | null>(null)
  const send = useUpload()
  const close = () => {
    setOpen(false)
    setFile(null)
    send.reset()
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (file) send.mutate({ entity, file }, { onSuccess: close })
  }
  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)}>
        <Upload aria-hidden /> Upload data
      </Button>
      <Dialog open={open} onOpenChange={(next) => (next ? setOpen(true) : close())}>
        <DialogContent>
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Upload data</DialogTitle>
              <DialogDescription>Rows that fail validation are rejected and logged; the rest load.</DialogDescription>
            </DialogHeader>
            <div className="space-y-1.5">
              <Label htmlFor="entity">Data type</Label>
              <Select value={entity} onValueChange={setEntity}>
                <SelectTrigger id="entity" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {ENTITIES.map(([value, label]) => (
                    <SelectItem key={value} value={value}>
                      {label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="file">CSV file</Label>
              <input
                id="file"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="block w-full rounded-md border bg-card text-sm file:mr-3 file:min-h-11 file:cursor-pointer file:border-0 file:bg-accent file:px-3 file:font-medium file:text-accent-foreground"
              />
            </div>
            {send.error && <ErrorNote error={send.error} />}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={close}>
                Cancel
              </Button>
              <Button type="submit" disabled={!file || send.isPending}>
                Upload file
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}
