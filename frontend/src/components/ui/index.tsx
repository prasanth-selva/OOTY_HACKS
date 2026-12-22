import type { ButtonHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react';
import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react';
import { cn } from '../../lib/cn';

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'tactical';
type ButtonSize = 'sm' | 'md' | 'icon';

export function Button({
  className,
  variant = 'secondary',
  size = 'md',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: ButtonSize }) {
  const variants: Record<ButtonVariant, string> = {
    primary:
      'bg-ember text-ink-950 hover:bg-ember-soft border border-ember/60 font-semibold shadow-[0_6px_20px_-10px_rgba(255,107,44,0.8)]',
    secondary:
      'bg-ink-750 text-slate-200 hover:bg-ink-700 border border-ink-600/80',
    ghost: 'bg-transparent text-slate-300 hover:bg-ink-750 border border-transparent',
    danger: 'bg-red-950/60 text-red-200 hover:bg-red-900/60 border border-red-800/70',
    tactical: 'bg-tactical/15 text-tactical-soft hover:bg-tactical/25 border border-tactical/40',
  };
  const sizes: Record<ButtonSize, string> = {
    sm: 'h-8 px-2.5 text-xs rounded-md gap-1.5',
    md: 'h-9 px-3.5 text-sm rounded-lg gap-2',
    icon: 'h-9 w-9 rounded-lg justify-center',
  };
  return (
    <button
      type="button"
      className={cn(
        'inline-flex items-center whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-45',
        variants[variant],
        sizes[size],
        className,
      )}
      {...props}
    />
  );
}

export function Card({
  children,
  className,
  title,
  subtitle,
  action,
  icon,
}: {
  children?: ReactNode;
  className?: string;
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <section className={cn('panel', className)}>
      {(title || action) && (
        <header className="panel-header">
          <div className="flex min-w-0 items-center gap-2.5">
            {icon && <span className="text-slate-500">{icon}</span>}
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold tracking-tight text-slate-100">{title}</h2>
              {subtitle && <p className="mt-0.5 truncate text-xs text-slate-500">{subtitle}</p>}
            </div>
          </div>
          {action && (
            <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">{action}</div>
          )}
        </header>
      )}
      {children}
    </section>
  );
}

export function Badge({
  children,
  tone = 'neutral',
  className,
}: {
  children: ReactNode;
  tone?: 'neutral' | 'ember' | 'amber' | 'forest' | 'cyan' | 'danger' | 'violet';
  className?: string;
}) {
  const tones = {
    neutral: 'border-ink-600 bg-ink-750 text-slate-300',
    ember: 'border-ember/40 bg-ember/10 text-ember-soft',
    amber: 'border-amberrisk/40 bg-amberrisk/10 text-amberrisk-soft',
    forest: 'border-forest/40 bg-forest/10 text-forest-soft',
    cyan: 'border-tactical/40 bg-tactical/10 text-tactical-soft',
    danger: 'border-red-700/60 bg-red-950/50 text-red-300',
    violet: 'border-violet-700/50 bg-violet-950/40 text-violet-300',
  } as const;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium leading-none',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Select({
  className,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        'h-9 rounded-lg border border-ink-600/80 bg-ink-800 px-3 text-sm text-slate-200 outline-none transition-colors hover:border-ink-500 focus:border-tactical',
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = 'default',
  icon,
  className,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: 'default' | 'ember' | 'amber' | 'forest' | 'cyan' | 'danger';
  icon?: ReactNode;
  className?: string;
}) {
  const toneClasses = {
    default: 'text-slate-100',
    ember: 'text-ember',
    amber: 'text-amberrisk',
    forest: 'text-forest-soft',
    cyan: 'text-tactical-soft',
    danger: 'text-red-400',
  } as const;
  return (
    <div className={cn('panel px-4 py-3', className)}>
      <div className="flex items-center justify-between gap-2">
        <span className="kpi-label">{label}</span>
        {icon && <span className="text-slate-600">{icon}</span>}
      </div>
      <div className={cn('mono mt-2 text-2xl font-semibold leading-none tracking-tight', toneClasses[tone])}>
        {value}
      </div>
      {hint && <div className="mt-2 text-xs leading-snug text-slate-500">{hint}</div>}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('h-4 w-4 animate-spin', className)} aria-hidden="true" />;
}

export function LoadingState({ label = 'Loading evidence…' }: { label?: string }) {
  return (
    <div className="flex flex-col gap-3 p-6" role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-sm text-slate-400">
        <Spinner />
        {label}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[0, 1, 2, 3].map((item) => (
          <div key={item} className="h-20 animate-pulse rounded-xl border border-ink-700/60 bg-ink-800/50" />
        ))}
      </div>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  offline,
}: {
  message: string;
  onRetry?: () => void;
  offline?: boolean;
}) {
  return (
    <div className="flex flex-col items-start gap-3 rounded-xl border border-red-900/50 bg-red-950/20 p-5" role="alert">
      <div className="flex items-center gap-2 text-sm font-medium text-red-300">
        <AlertTriangle className="h-4 w-4" />
        {offline ? 'Backend offline' : 'Could not load this view'}
      </div>
      <p className="max-w-2xl text-sm leading-relaxed text-red-200/80">{message}</p>
      {onRetry && (
        <Button onClick={onRetry} size="sm">
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </Button>
      )}
    </div>
  );
}

export function EmptyState({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-ink-600 p-8 text-center">
      <Inbox className="h-5 w-5 text-slate-600" />
      <p className="text-sm font-medium text-slate-300">{title}</p>
      {detail && <p className="max-w-md text-xs leading-relaxed text-slate-500">{detail}</p>}
    </div>
  );
}

export function ProgressBar({ value, tone = 'ember' }: { value: number; tone?: 'ember' | 'cyan' | 'forest' }) {
  const tones = { ember: 'bg-ember', cyan: 'bg-tactical', forest: 'bg-forest' } as const;
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-700">
      <div
        className={cn('h-full rounded-full transition-[width] duration-300', tones[tone])}
        style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
      />
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  tag,
}: {
  title: string;
  description: string;
  actions?: ReactNode;
  tag?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3 pb-1 md:flex-row md:items-end md:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-slate-50 md:text-2xl">{title}</h1>
          {tag}
        </div>
        <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-400">{description}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function InfoNote({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'warning' | 'info' }) {
  const tones = {
    neutral: 'border-ink-700 bg-ink-850/60 text-slate-400',
    warning: 'border-amberrisk/30 bg-amberrisk/5 text-amberrisk-soft',
    info: 'border-tactical/25 bg-tactical/5 text-tactical-soft',
  } as const;
  return (
    <div className={cn('rounded-lg border px-3 py-2 text-xs leading-relaxed', tones[tone])}>
      {children}
    </div>
  );
}
