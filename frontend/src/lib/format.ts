export function fmtNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return value.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

export function fmtProbability(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return value.toFixed(digits);
}

export function fmtMinutes(steps: number | null | undefined): string {
  if (steps === null || steps === undefined) return '—';
  const minutes = steps * 10;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `${rest} min`;
  return `${hours}h ${rest.toString().padStart(2, '0')}m`;
}

export function fmtDistance(metres: number | null | undefined): string {
  if (metres === null || metres === undefined || Number.isNaN(metres)) return '—';
  if (metres >= 1000) return `${(metres / 1000).toFixed(1)} km`;
  return `${metres.toFixed(0)} m`;
}

export function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function cellIdFromIndex(index: number): string {
  return `C${index.toString().padStart(4, '0')}`;
}

export function cellIndexFromId(id: string): number | null {
  if (!/^C\d{4}$/.test(id)) return null;
  const value = Number(id.slice(1));
  return value >= 0 && value < 4096 ? value : null;
}

export function cellCoords(index: number): { row: number; col: number; x_m: number; y_m: number } {
  const row = Math.floor(index / 64);
  const col = index % 64;
  return { row, col, x_m: col * 100, y_m: row * 100 };
}

export function windCompassLabel(degrees: number | null | undefined): string {
  if (degrees === null || degrees === undefined || Number.isNaN(degrees)) return 'Unknown';
  const directions = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
  return directions[Math.round((((degrees % 360) + 360) % 360) / 22.5) % 16];
}

export function strategyLabel(strategy: string): string {
  switch (strategy) {
    case 'none':
      return 'No intervention';
    case 'conventional':
      return 'Conventional baseline';
    case 'optimized':
      return 'AI-optimised adaptive';
    default:
      return strategy;
  }
}

export function statusLabel(status: string): string {
  return status
    .split('_')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}
