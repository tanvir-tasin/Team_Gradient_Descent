import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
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
  const location = useLocation()
  const links = [
    { to: '/', label: 'Queue', end: true },
    { to: '/overview', label: 'Overview' },
    { to: '/cases', label: 'Cases' },
    { to: '/data', label: 'Data review' },
    ...(can() ? [{ to: '/demo', label: 'Demo' }] : []),
  ]
  const status = health.data?.status ?? 'ok'
  // Top-level section, so moving between pages replays the entrance but a query change does not.
  const section = location.pathname.split('/')[1] || 'queue'

  return (
    <div className="flex min-h-dvh w-full flex-col">
      <header className="sticky top-0 z-[1000] w-full border-b bg-card/85 backdrop-blur-md">
        <div className="flex h-14 items-center gap-3 px-3 md:px-6">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu" onClick={() => setMenuOpen(true)}>
            <Menu />
          </Button>
          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <span className="grid size-8 place-items-center rounded-lg bg-ink text-white">
              <Droplets className="size-4" aria-hidden />
            </span>
            <span className="hidden sm:inline">Leak Prioritization</span>
          </div>
          <nav aria-label="Main" className="ml-4 hidden h-full items-stretch gap-1 md:flex">
            {links.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                className={({ isActive }) =>
                  cn(
                    'relative flex items-center px-3 text-sm font-medium transition-colors duration-150',
                    'after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:origin-left after:rounded-full after:bg-primary after:transition-transform after:duration-200 after:ease-ui',
                    isActive ? 'text-foreground after:scale-x-100' : 'text-muted-foreground after:scale-x-0 hover:text-foreground hover:after:scale-x-100 hover:after:bg-input',
                  )
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="hidden items-center gap-2 text-muted-foreground lg:flex" title={queue.data ? `Data as of ${localTime(queue.data.as_of)}` : undefined}>
              <span className={cn('size-2 rounded-full', HEALTH_TONE[status], status !== 'ok' && 'pulse-dot')} aria-hidden />
              {HEALTH_TEXT[status]}
            </span>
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
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                onClick={() => setMenuOpen(false)}
                className={({ isActive }) =>
                  cn('hit flex items-center rounded-lg px-3 py-2 text-sm font-medium transition-colors duration-150', isActive ? 'bg-accent text-accent-foreground' : 'text-muted-foreground hover:bg-muted')
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>
          <p className="mt-4 flex items-center gap-2 px-4 text-xs text-muted-foreground">
            <span className={cn('size-2 rounded-full', HEALTH_TONE[status])} aria-hidden />
            {HEALTH_TEXT[status]}
          </p>
        </SheetContent>
      </Sheet>

      {/* System-wide warnings come from the server and sit above every page. */}
      {queue.data && queue.data.banners.length > 0 && (
        <div className="w-full space-y-2 border-b bg-card/85 px-3 py-2 backdrop-blur-md md:px-6">
          {queue.data.banners.map((banner) => (
            <Notice key={banner} tone={queue.data!.ranker === 'fallback' || queue.data!.stale_snapshot ? 'risk' : 'warn'}>
              {banner}
            </Notice>
          ))}
        </div>
      )}

      <main key={section} className="page enter flex-1 px-3 py-4 md:px-6 md:py-6">
        <Outlet />
      </main>

      {queue.data && (
        <footer className="w-full border-t bg-card/70 px-3 py-2 text-xs text-muted-foreground md:px-6">
          <div className="page flex flex-wrap gap-x-4 gap-y-1">
            <span>Data as of {localTime(queue.data.as_of)}</span>
            <span>Policy v{queue.data.policy_version}</span>
            <span>Ranker: {queue.data.ranker}</span>
            <span>Ingest: {queue.data.global_ingest_status}</span>
          </div>
        </footer>
      )}
    </div>
  )
}
