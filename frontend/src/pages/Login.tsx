import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import { Droplets } from 'lucide-react'
import { useAuth } from '@/auth/AuthContext'
import { ErrorNote } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export function Login() {
  const { user, signIn } = useAuth()
  const [username, setUsername] = useState('coordinator')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  if (user) return <Navigate to="/" replace />

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await signIn(username.trim(), password)
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-dvh w-full items-center justify-center px-4 py-8">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-lg border bg-card p-6">
        <div className="space-y-1">
          <Droplets className="size-7 text-primary" aria-hidden />
          <h1 className="text-xl font-semibold">Sign in</h1>
          <p className="text-sm text-muted-foreground">Leak Prioritization Command Platform</p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="username">Username</Label>
          <Input id="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="password">Password</Label>
          <Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        {error !== null && <ErrorNote error={error} />}
        <Button type="submit" className="w-full" disabled={busy}>
          Sign in
        </Button>
      </form>
    </main>
  )
}
