import { resampleBounded } from './interpolation';
import { GRID_SIZE } from './types';

export type ContourPoint = { x: number; y: number };
export type ContourSegment = [ContourPoint, ContourPoint];
export interface TerrainContour {
  elevation: number;
  major: boolean;
  segments: ContourSegment[];
}

function niceInterval(span: number): number {
  const raw = Math.max(1, span / 8);
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return step * magnitude;
}

function segmentsFor(field: Float32Array, resolution: number, threshold: number): ContourSegment[] {
  const result: ContourSegment[] = [];
  const point = (edge: number, x: number, y: number, tl: number, tr: number, br: number, bl: number): ContourPoint => {
    const interpolate = (a: number, b: number) => Math.abs(b - a) < 1e-8 ? 0.5 : Math.min(1, Math.max(0, (threshold - a) / (b - a)));
    const scale = (GRID_SIZE - 1) / (resolution - 1);
    if (edge === 0) return { x: (x + interpolate(tl, tr)) * scale, y: y * scale };
    if (edge === 1) return { x: (x + 1) * scale, y: (y + interpolate(tr, br)) * scale };
    if (edge === 2) return { x: (x + interpolate(bl, br)) * scale, y: (y + 1) * scale };
    return { x: x * scale, y: (y + interpolate(tl, bl)) * scale };
  };
  const cases: Record<number, [number, number][]> = {
    1: [[3, 2]], 2: [[2, 1]], 3: [[3, 1]], 4: [[0, 1]], 5: [[0, 3], [2, 1]],
    6: [[0, 2]], 7: [[0, 3]], 8: [[0, 3]], 9: [[0, 2]], 10: [[0, 1], [3, 2]],
    11: [[0, 1]], 12: [[3, 1]], 13: [[2, 1]], 14: [[3, 2]],
  };
  for (let y = 0; y < resolution - 1; y += 1) {
    for (let x = 0; x < resolution - 1; x += 1) {
      const tl = field[y * resolution + x];
      const tr = field[y * resolution + x + 1];
      const bl = field[(y + 1) * resolution + x];
      const br = field[(y + 1) * resolution + x + 1];
      const code = (tl >= threshold ? 8 : 0) | (tr >= threshold ? 4 : 0) | (br >= threshold ? 2 : 0) | (bl >= threshold ? 1 : 0);
      for (const [a, b] of cases[code] ?? []) result.push([point(a, x, y, tl, tr, br, bl), point(b, x, y, tl, tr, br, bl)]);
    }
  }
  return result;
}

export function buildTerrainContours(elevation: number[], resolution = 160): TerrainContour[] {
  const min = Math.min(...elevation);
  const max = Math.max(...elevation);
  const interval = niceInterval(max - min);
  const first = Math.ceil(min / interval) * interval;
  const field = resampleBounded(elevation, resolution);
  const contours: TerrainContour[] = [];
  for (let level = first; level < max; level += interval) {
    contours.push({
      elevation: level,
      major: Math.round(level / interval) % 2 === 0,
      segments: segmentsFor(field, resolution, level),
    });
  }
  return contours;
}

export function buildThresholdContours(values: number[], thresholds: number[], resolution = 128): TerrainContour[] {
  const field = resampleBounded(values, resolution);
  return thresholds.map((threshold, index) => ({
    elevation: threshold,
    major: index === thresholds.length - 1,
    segments: segmentsFor(field, resolution, threshold),
  }));
}
