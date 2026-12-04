import { useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { Droplets, LogOut, Menu } from 'lucide-react'
import { useAuth } from '@/auth/AuthContext'
import { useHealth, useQueue } from '@/api/hooks'
import { localTime, roleLabel } from '@/lib/labels'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Notice } from '@/components/bits'
import { cn } from '@/lib/utils'

const HEALTH_TONE = { ok: 'bg-ok', degraded: 'bg-warn', down: 'bg-risk' } as const
const HEALTH_TEXT = { ok: 'All systems normal', degraded: 'Running degraded', down: 'System down' } as const

export function AppShell() {
  const { user, signOut, can } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  const queue = useQueue()
  const health = useHealth()
  const links = [
    { to: '/', label: 'Priority queue', end: true },
    { to: '/cases', label: 'Cases' },
    { to: '/data', label: 'Data review' },
    ...(can() ? [{ to: '/demo', label: 'Demo controls' }] : []),
  ]
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    cn(
      'hit flex items-center rounded-md px-3 py-2 text-sm font-medium',
      isActive ? 'bg-accent text-accent-foreground' : 'text-muted-foreground hover:text-foreground',
    )
  const status = health.data?.status ?? 'ok'

  return (
    <div className="flex min-h-dvh w-full flex-col">
      <header className="sticky top-0 z-[1000] w-full border-b bg-card">
        <div className="flex h-14 items-center gap-3 px-3 md:px-6">
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            aria-label="Open menu"
            onClick={() => setMenuOpen(true)}
          >
            <Menu />
          </Button>
          <div className="flex items-center gap-2 font-semibold">
            <Droplets className="size-5 text-primary" aria-hidden />
            <span className="hidden sm:inline">Leak Prioritization</span>
          </div>
          <nav aria-label="Main" className="ml-4 hidden items-center gap-1 md:flex">
            {links.map((link) => (
              <NavLink key={link.to} to={link.to} end={link.end} className={linkClass}>
                {link.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="hidden items-center gap-1.5 text-muted-foreground lg:flex" title="System health">
              <span className={cn('size-2 rounded-full', HEALTH_TONE[status])} aria-hidden />
              {HEALTH_TEXT[status]}
            </span>
            {queue.data && (
              <span className="hidden text-muted-foreground lg:inline" title="Replay clock, Bangladesh time">
                Data as of {localTime(queue.data.as_of)}
              </span>
            )}
            <span className="hidden text-right leading-tight sm:block">
              <span className="block font-medium">{user?.full_name}</span>
              <span className="block text-xs text-muted-foreground">{user && roleLabel(user.role)}</span>
            </span>
            <Button variant="outline" size="sm" onClick={signOut}>
              <LogOut aria-hidden /> Sign out
            </Button>
          </div>
        </div>
      </header>

      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side="left" className="w-72">
          <SheetHeader>
            <SheetTitle>Leak Prioritization</SheetTitle>
            <SheetDescription>
              {user?.full_name} · {user && roleLabel(user.role)}
            </SheetDescription>
          </SheetHeader>
          <nav aria-label="Main" className="flex flex-col gap-1 px-4">
            {links.map((link) => (
              <NavLink key={link.to} to={link.to} end={link.end} className={linkClass} onClick={() => setMenuOpen(false)}>
                {link.label}
              </NavLink>
            ))}
          </nav>
          <p className="mt-4 px-4 text-xs text-muted-foreground">
            {HEALTH_TEXT[status]}
            {queue.data && <> · data as of {localTime(queue.data.as_of)}</>}
          </p>
        </SheetContent>
      </Sheet>

      {/* System-wide warnings come from the server and sit above every page. */}
      {queue.data && queue.data.banners.length > 0 && (
        <div className="w-full space-y-2 border-b bg-card px-3 py-2 md:px-6">
          {queue.data.banners.map((banner) => (
            <Notice key={banner} tone={queue.data!.ranker === 'fallback' || queue.data!.stale_snapshot ? 'risk' : 'warn'}>
              {banner}
            </Notice>
          ))}
        </div>
      )}

      <main className="page flex-1 px-3 py-4 md:px-6 md:py-6">
        <Outlet />
      </main>
    </div>
  )
}
