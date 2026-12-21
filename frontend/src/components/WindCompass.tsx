import { windCompassLabel } from '../lib/format';

export function WindCompass({
  direction,
  speed,
  size = 92,
}: {
  direction: number | null;
  speed: number | null;
  size?: number;
}) {
  const known = direction !== null && Number.isFinite(direction);
  const toward = known ? ((direction as number) + 180) % 360 : 0;
  return (
    <div className="flex items-center gap-3">
      <svg
        width={size}
        height={size}
        viewBox="0 0 100 100"
        role="img"
        aria-label={
          known ? `Wind from ${direction.toFixed(0)} degrees at ${speed?.toFixed(1) ?? 'unknown'} metres per second` : 'Wind direction unavailable'
        }
        className="shrink-0"
      >
        <circle cx="50" cy="50" r="44" fill="#0b0d11" stroke="#2a323f" strokeWidth="1.5" />
        <circle cx="50" cy="50" r="30" fill="none" stroke="#1d232d" strokeWidth="1" strokeDasharray="2 3" />
        {[0, 90, 180, 270].map((angle) => (
          <line
            key={angle}
            x1="50"
            y1="10"
            x2="50"
            y2="16"
            stroke="#64748b"
            strokeWidth="1.5"
            transform={`rotate(${angle} 50 50)`}
          />
        ))}
        <text x="50" y="21" textAnchor="middle" fontSize="9" fill="#94a3b8" fontFamily="ui-monospace, monospace">N</text>
        <text x="82" y="53" textAnchor="middle" fontSize="9" fill="#64748b" fontFamily="ui-monospace, monospace">E</text>
        <text x="50" y="88" textAnchor="middle" fontSize="9" fill="#64748b" fontFamily="ui-monospace, monospace">S</text>
        <text x="18" y="53" textAnchor="middle" fontSize="9" fill="#64748b" fontFamily="ui-monospace, monospace">W</text>
        {known ? (
          <g transform={`rotate(${toward} 50 50)`}>
            <line x1="50" y1="50" x2="50" y2="24" stroke="#38bdf8" strokeWidth="3" strokeLinecap="round" />
            <polygon points="50,16 44,30 56,30" fill="#38bdf8" />
            <circle cx="50" cy="50" r="3.5" fill="#e2e8f0" />
          </g>
        ) : (
          <text x="50" y="55" textAnchor="middle" fontSize="8" fill="#64748b">NO DATA</text>
        )}
      </svg>
      <div className="min-w-0">
        <div className="mono text-lg font-semibold text-tactical-soft">
          {known ? `${speed?.toFixed(1) ?? '—'} m/s` : '—'}
        </div>
        <div className="text-xs text-slate-400">
          {known ? `From ${direction?.toFixed(0)}° ${windCompassLabel(direction)}` : 'Wind unavailable'}
        </div>
        <div className="mt-1 text-[10px] leading-snug text-slate-600">
          Arrow shows the direction the wind blows toward.
        </div>
      </div>
    </div>
  );
}
