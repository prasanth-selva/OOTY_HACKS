import type { ReactNode } from 'react';
import { Crosshair } from 'lucide-react';
import { cellCoords, cellIdFromIndex } from '../lib/format';

export interface InspectorRow {
  label: string;
  value: ReactNode;
  tone?: 'default' | 'ember' | 'amber' | 'forest' | 'cyan' | 'danger';
}

const toneClasses = {
  default: 'text-slate-200',
  ember: 'text-ember-soft',
  amber: 'text-amberrisk-soft',
  forest: 'text-forest-soft',
  cyan: 'text-tactical-soft',
  danger: 'text-red-300',
} as const;

export function CellInspector({
  index,
  title = 'Cell inspector',
  rows,
  emptyHint = 'Click any cell on the map to inspect its values.',
  footer,
}: {
  index: number | null;
  title?: string;
  rows: InspectorRow[];
  emptyHint?: string;
  footer?: ReactNode;
}) {
  if (index === null) {
    return (
      <div className="rounded-lg border border-dashed border-ink-600 p-4 text-xs leading-relaxed text-slate-500">
        <div className="mb-1 flex items-center gap-1.5 text-slate-400">
          <Crosshair className="h-3.5 w-3.5" /> {title}
        </div>
        {emptyHint}
      </div>
    );
  }
  const coords = cellCoords(index);
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
          <Crosshair className="h-3.5 w-3.5" /> {title}
        </div>
        <div className="mono rounded-md border border-ink-600 bg-ink-800 px-2 py-0.5 text-xs text-tactical-soft">
          {cellIdFromIndex(index)}
        </div>
      </div>
      <div className="text-[11px] text-slate-500">
        Grid col {coords.col}, row {coords.row} · map position {coords.x_m} m E, {coords.y_m} m N
      </div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-2">
        {rows.map((row) => (
          <div key={row.label} className="min-w-0">
            <dt className="truncate text-[10px] uppercase tracking-wider text-slate-500">{row.label}</dt>
            <dd className={`mono mt-0.5 truncate text-sm ${toneClasses[row.tone ?? 'default']}`}>{row.value}</dd>
          </div>
        ))}
      </dl>
      {footer && <div className="border-t border-ink-700/70 pt-2 text-[11px] leading-relaxed text-slate-500">{footer}</div>}
    </div>
  );
}

export function Legend({
  items,
  title,
}: {
  items: { color: string; label: string; pattern?: 'hatch' }[];
  title?: string;
}) {
  return (
    <div>
      {title && <div className="kpi-label mb-1.5">{title}</div>}
      <div className="flex flex-wrap gap-x-4 gap-y-1.5">
        {items.map((item) => (
          <div key={item.label} className="flex items-center gap-1.5 text-[11px] text-slate-400">
            <span
              className={`inline-block h-2.5 w-2.5 rounded-sm border border-black/30 ${item.pattern === 'hatch' ? 'hatch-unavailable' : ''}`}
              style={item.pattern ? undefined : { backgroundColor: item.color }}
            />
            {item.label}
          </div>
        ))}
      </div>
    </div>
  );
}
