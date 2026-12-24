import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  BrainCircuit,
  ClipboardCheck,
  Cpu,
  FileText,
  Flame,
  FlaskConical,
  Menu,
  Mountain,
  Radar,
  RadioTower,
  RefreshCw,
  Shield,
  WifiOff,
  X,
} from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { cn } from '../lib/cn';
import { fmtMinutes } from '../lib/format';
import { Badge, Button, ErrorState, Select, Spinner } from './ui';

const NAV_ITEMS = [
  { to: '/', label: 'Mission Control', icon: Radar, end: true },
  { to: '/terrain', label: 'Terrain Intelligence', icon: Mountain },
  { to: '/predictive', label: 'Predictive Intelligence', icon: BrainCircuit },
  { to: '/blackout', label: 'BLACKOUT Command', icon: RadioTower },
  { to: '/containment', label: 'Containment Ops', icon: Shield },
  { to: '/simulation', label: 'Simulation Lab', icon: FlaskConical },
  { to: '/strategies', label: 'Strategy Comparison', icon: BarChart3 },
  { to: '/adaption', label: 'Adaption AI Lab', icon: Cpu },
  { to: '/evaluation', label: 'Evaluation Center', icon: ClipboardCheck },
  { to: '/reports', label: 'Technical Reports', icon: FileText },
];

export function Layout() {
  const location = useLocation();
  const {
    scenarios,
    scenarioId,
    cutoffStep,
    initStatus,
    initError,
    online,
    quality,
    init,
    setScenario,
    setCutoff,
    setQuality,
  } = useAppStore();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (initStatus === 'idle') void init();
  }, [initStatus, init]);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  const activeScenario = scenarios.find((item) => item.scenario_id === scenarioId);
  const checkpoints = activeScenario?.checkpoints ?? [18, 30, 42, 54, 66];

  return (
    <div className="flex min-h-screen">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-tactical focus:px-3 focus:py-2 focus:text-ink-950"
      >
        Skip to main content
      </a>

      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 md:hidden"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-ink-700/70 bg-ink-900/95 backdrop-blur transition-transform md:sticky md:top-0 md:h-screen md:translate-x-0',
          mobileOpen ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="flex items-center gap-3 border-b border-ink-700/70 px-4 py-4">
          <div className="relative flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-ember to-ember-deep shadow-glow">
            <Flame className="h-5 w-5 text-ink-950" strokeWidth={2.4} />
          </div>
          <div className="min-w-0">
            <div className="text-[15px] font-bold tracking-[0.18em] text-slate-50">FIRELINE</div>
            <div className="truncate text-[10px] uppercase tracking-[0.1em] text-slate-500">
              Wildfire Intelligence
            </div>
          </div>
          <button
            type="button"
            className="ml-auto rounded-md p-1 text-slate-400 hover:bg-ink-750 md:hidden"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-2 py-3" aria-label="Primary">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  'group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors',
                  isActive
                    ? 'bg-ember/10 text-ember-soft ring-1 ring-inset ring-ember/30'
                    : 'text-slate-400 hover:bg-ink-800 hover:text-slate-200',
                )
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon
                    className={cn('h-4 w-4 shrink-0', isActive ? 'text-ember' : 'text-slate-500 group-hover:text-slate-300')}
                  />
                  <span className="truncate">{item.label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-ink-700/70 px-4 py-3 text-[11px] leading-relaxed text-slate-500">
          <div className="flex items-center gap-2">
            <span
              className={cn(
                'h-1.5 w-1.5 rounded-full',
                online ? 'bg-forest-soft' : 'bg-red-400',
              )}
            />
            {online ? 'Local backend connected' : 'Backend unreachable'}
          </div>
          <div className="mt-1.5">Synthetic benchmark only.</div>
          <div>Offline-first core · OOTY HACKS 2026</div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-ink-700/70 bg-ink-950/85 backdrop-blur">
          <div className="flex flex-wrap items-center gap-2 px-3 py-2.5 md:px-5">
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </Button>

            <div className="flex items-center gap-2">
              <label className="sr-only" htmlFor="scenario-select">
                Scenario
              </label>
              <Select
                id="scenario-select"
                value={scenarioId}
                onChange={(event) => setScenario(event.target.value as typeof scenarioId)}
                aria-label="Scenario"
                className="h-8 text-xs"
              >
                {scenarios.map((scenario) => (
                  <option key={scenario.scenario_id} value={scenario.scenario_id}>
                    {scenario.scenario_id} · {scenario.has_truth ? 'calibration' : 'blind'}
                  </option>
                ))}
              </Select>
              <label className="sr-only" htmlFor="checkpoint-select">
                Checkpoint
              </label>
              <Select
                id="checkpoint-select"
                value={cutoffStep}
                onChange={(event) => setCutoff(Number(event.target.value))}
                aria-label="Checkpoint step"
                className="h-8 text-xs"
              >
                {checkpoints.map((step) => (
                  <option key={step} value={step}>
                    Step {step} · {fmtMinutes(step)}
                  </option>
                ))}
              </Select>
            </div>

            <div className="ml-auto flex items-center gap-2">
              <Badge tone="amber" className="hidden sm:inline-flex">
                Synthetic benchmark
              </Badge>
              <Badge tone={online ? 'forest' : 'danger'}>
                {online ? (
                  <>
                    <Activity className="h-3 w-3" /> Local
                  </>
                ) : (
                  <>
                    <WifiOff className="h-3 w-3" /> Offline
                  </>
                )}
              </Badge>
              <label className="sr-only" htmlFor="quality-select">
                Graphics quality
              </label>
              <Select
                id="quality-select"
                value={quality}
                onChange={(event) => setQuality(event.target.value as typeof quality)}
                aria-label="Graphics quality"
                className="hidden h-8 text-xs sm:block"
                title="Graphics quality for canvas rendering"
              >
                <option value="high">Graphics: Ultra</option>
                <option value="balanced">Graphics: Balanced</option>
                <option value="low">Graphics: Performance</option>
              </Select>
            </div>
          </div>
          {!online && (
            <div className="flex flex-wrap items-center gap-2 border-t border-red-900/40 bg-red-950/30 px-4 py-2 text-xs text-red-200">
              <WifiOff className="h-3.5 w-3.5" />
              The backend is offline. Start it on 127.0.0.1:8000, then retry.
              <Button size="sm" variant="ghost" onClick={() => void init()} className="ml-auto h-6 text-xs">
                <RefreshCw className="h-3 w-3" /> Retry connection
              </Button>
            </div>
          )}
        </header>

        <main id="main-content" className="mx-auto w-full max-w-[1600px] flex-1 px-3 py-4 md:px-5 md:py-5">
          {initStatus === 'loading' && scenarios.length === 0 ? (
            <div className="flex items-center gap-2 p-8 text-sm text-slate-400">
              <Spinner /> Loading platform data…
            </div>
          ) : initStatus === 'error' && scenarios.length === 0 ? (
            <ErrorState
              message={initError ?? 'Cannot reach the FIRELINE backend at 127.0.0.1:8000.'}
              onRetry={() => void init()}
              offline
            />
          ) : (
            <Outlet />
          )}
        </main>
      </div>
    </div>
  );
}
