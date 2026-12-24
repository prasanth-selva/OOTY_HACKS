import { GRID_SIZE } from './types';

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function sampleNearest(values: number[], gx: number, gy: number): number {
  const x = clamp(Math.round(gx), 0, GRID_SIZE - 1);
  const y = clamp(Math.round(gy), 0, GRID_SIZE - 1);
  return values[y * GRID_SIZE + x] ?? 0;
}

export function sampleBilinear(values: number[], gx: number, gy: number): number {
  const x = clamp(gx, 0, GRID_SIZE - 1);
  const y = clamp(gy, 0, GRID_SIZE - 1);
  const x0 = Math.floor(x);
  const y0 = Math.floor(y);
  const x1 = Math.min(GRID_SIZE - 1, x0 + 1);
  const y1 = Math.min(GRID_SIZE - 1, y0 + 1);
  const tx = x - x0;
  const ty = y - y0;
  const top = (values[y0 * GRID_SIZE + x0] ?? 0) * (1 - tx) + (values[y0 * GRID_SIZE + x1] ?? 0) * tx;
  const bottom = (values[y1 * GRID_SIZE + x0] ?? 0) * (1 - tx) + (values[y1 * GRID_SIZE + x1] ?? 0) * tx;
  return top * (1 - ty) + bottom * ty;
}

function cubic(p0: number, p1: number, p2: number, p3: number, t: number): number {
  const a = -0.5 * p0 + 1.5 * p1 - 1.5 * p2 + 0.5 * p3;
  const b = p0 - 2.5 * p1 + 2 * p2 - 0.5 * p3;
  const c = -0.5 * p0 + 0.5 * p2;
  return ((a * t + b) * t + c) * t + p1;
}

/** Bounded Catmull-Rom interpolation. The local 4×4 range prevents overshoot. */
export function sampleBicubicBounded(values: number[], gx: number, gy: number): number {
  const x = clamp(gx, 0, GRID_SIZE - 1);
  const y = clamp(gy, 0, GRID_SIZE - 1);
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  const tx = x - ix;
  const ty = y - iy;
  const rows: number[] = [];
  let localMin = Number.POSITIVE_INFINITY;
  let localMax = Number.NEGATIVE_INFINITY;
  for (let offsetY = -1; offsetY <= 2; offsetY += 1) {
    const samples: number[] = [];
    const sy = clamp(iy + offsetY, 0, GRID_SIZE - 1);
    for (let offsetX = -1; offsetX <= 2; offsetX += 1) {
      const sx = clamp(ix + offsetX, 0, GRID_SIZE - 1);
      const value = values[sy * GRID_SIZE + sx] ?? 0;
      samples.push(value);
      localMin = Math.min(localMin, value);
      localMax = Math.max(localMax, value);
    }
    rows.push(cubic(samples[0], samples[1], samples[2], samples[3], tx));
  }
  return clamp(cubic(rows[0], rows[1], rows[2], rows[3], ty), localMin, localMax);
}

export function resampleBounded(values: number[], resolution: number): Float32Array {
  const field = new Float32Array(resolution * resolution);
  for (let y = 0; y < resolution; y += 1) {
    const gy = (y / (resolution - 1)) * (GRID_SIZE - 1);
    for (let x = 0; x < resolution; x += 1) {
      const gx = (x / (resolution - 1)) * (GRID_SIZE - 1);
      field[y * resolution + x] = sampleBicubicBounded(values, gx, gy);
    }
  }
  return field;
}
