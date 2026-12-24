import type { TerrainPayload } from '../types';
import {
  UNAVAILABLE,
  UNAVAILABLE_DARK,
  cyanRamp,
  emberRamp,
  reliabilityRamp,
  riskRamp,
  uncertaintyRamp,
  type RGBA,
} from '../palette';
import { sampleBicubicBounded, sampleBilinear, sampleNearest } from './interpolation';
import { GRID_SIZE, type ScientificLayer } from './types';

const MATERIALS: Record<number, RGBA> = {
  0: [42, 91, 56, 255],
  1: [102, 103, 58, 255],
  2: [137, 119, 67, 255],
  3: [111, 113, 109, 255],
};

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function mix(a: RGBA, b: RGBA, amount: number): RGBA {
  const t = clamp01(amount);
  return [
    Math.round(a[0] + (b[0] - a[0]) * t),
    Math.round(a[1] + (b[1] - a[1]) * t),
    Math.round(a[2] + (b[2] - a[2]) * t),
    255,
  ];
}

function buildMaterialFields(terrain: TerrainPayload): number[][] {
  const fields = Array.from({ length: 4 }, () => Array<number>(GRID_SIZE * GRID_SIZE).fill(0));
  for (let row = 0; row < GRID_SIZE; row += 1) {
    for (let col = 0; col < GRID_SIZE; col += 1) {
      let total = 0;
      for (let dy = -3; dy <= 3; dy += 1) {
        for (let dx = -3; dx <= 3; dx += 1) {
          const y = Math.min(GRID_SIZE - 1, Math.max(0, row + dy));
          const x = Math.min(GRID_SIZE - 1, Math.max(0, col + dx));
          const weight = 1 / (1 + dx * dx + dy * dy);
          const category = terrain.land_cover[y * GRID_SIZE + x] ?? 0;
          fields[category][row * GRID_SIZE + col] += weight;
          total += weight;
        }
      }
      for (const field of fields) field[row * GRID_SIZE + col] /= total;
    }
  }
  return fields;
}

function materialColor(terrain: TerrainPayload, fields: number[][], gx: number, gy: number, gridMode: boolean): RGBA {
  if (gridMode) return MATERIALS[sampleNearest(terrain.land_cover, gx, gy)] ?? MATERIALS[0];
  const weights = fields.map((field) => sampleBilinear(field, gx, gy));
  const color: RGBA = [0, 0, 0, 255];
  for (let category = 0; category < weights.length; category += 1) {
    color[0] += MATERIALS[category][0] * weights[category];
    color[1] += MATERIALS[category][1] * weights[category];
    color[2] += MATERIALS[category][2] * weights[category];
  }
  return [Math.round(color[0]), Math.round(color[1]), Math.round(color[2]), 255];
}

function ramp(layer: Extract<ScientificLayer, { kind: 'probability' }>, value: number): RGBA {
  if (layer.ramp === 'risk') return riskRamp(value);
  if (layer.ramp === 'cyan') return cyanRamp(value);
  if (layer.ramp === 'uncertainty') return uncertaintyRamp(value);
  if (layer.ramp === 'reliability') return reliabilityRamp(value);
  return emberRamp(value);
}

function hatch(index: number): RGBA {
  const row = Math.floor(index / GRID_SIZE);
  const col = index % GRID_SIZE;
  return (row + col) % 4 < 2 ? UNAVAILABLE : UNAVAILABLE_DARK;
}

function terrainPixel(
  terrain: TerrainPayload,
  gx: number,
  gy: number,
  minElevation: number,
  span: number,
  gridMode: boolean,
  materialFields: number[][],
): RGBA {
  const sample = gridMode ? sampleNearest : sampleBicubicBounded;
  const elevation = sample(terrain.elevation_m, gx, gy);
  const delta = gridMode ? 1 : 0.42;
  const dx = (sample(terrain.elevation_m, gx + delta, gy) - sample(terrain.elevation_m, gx - delta, gy)) / (2 * delta * 100);
  const dy = (sample(terrain.elevation_m, gx, gy + delta) - sample(terrain.elevation_m, gx, gy - delta)) / (2 * delta * 100);
  const normalLength = Math.sqrt(dx * dx + dy * dy + 1);
  const nx = -dx / normalLength;
  const ny = -dy / normalLength;
  const nz = 1 / normalLength;
  const primary = clamp01(nx * -0.55 + ny * -0.62 + nz * 0.72);
  const fill = clamp01(nx * 0.45 + ny * 0.2 + nz * 0.87);
  const hillshade = 0.48 + primary * 0.48 + fill * 0.16;
  const normalizedElevation = clamp01((elevation - minElevation) / span);
  const fuel = sampleBilinear(terrain.fuel_density, gx, gy);
  const moisture = sampleBilinear(terrain.fuel_moisture, gx, gy);
  const slope = sampleBilinear(terrain.slope_deg, gx, gy);
  let color = materialColor(terrain, materialFields, gx, gy, gridMode);
  color = mix(color, [191, 181, 135, 255], normalizedElevation * 0.13);
  color = mix(color, [72, 108, 70, 255], moisture * 0.12);
  color = mix(color, [118, 91, 55, 255], clamp01((1 - moisture) * fuel) * 0.1);
  const relief = hillshade * (0.94 + Math.min(0.08, slope / 400));
  return [
    Math.round(Math.min(255, color[0] * relief)),
    Math.round(Math.min(255, color[1] * relief)),
    Math.round(Math.min(255, color[2] * relief)),
    255,
  ];
}

export interface SurfaceProduct {
  image: ImageData;
  resolution: number;
  generatedMs: number;
}

export function buildSurfaceImage(
  terrain: TerrainPayload,
  layer: ScientificLayer,
  resolution: number,
  gridMode = false,
  overlayOpacity = 1,
): SurfaceProduct {
  const started = performance.now();
  const image = new ImageData(resolution, resolution);
  const minElevation = Math.min(...terrain.elevation_m);
  const span = Math.max(1, Math.max(...terrain.elevation_m) - minElevation);
  const materialFields = buildMaterialFields(terrain);
  const put = (index: number, color: RGBA) => {
    const offset = index * 4;
    image.data[offset] = color[0];
    image.data[offset + 1] = color[1];
    image.data[offset + 2] = color[2];
    image.data[offset + 3] = 255;
  };
  for (let py = 0; py < resolution; py += 1) {
    const gy = (py / (resolution - 1)) * (GRID_SIZE - 1);
    for (let px = 0; px < resolution; px += 1) {
      const gx = (px / (resolution - 1)) * (GRID_SIZE - 1);
      const outputIndex = py * resolution + px;
      const sourceIndex = Math.round(gy) * GRID_SIZE + Math.round(gx);
      let color = terrainPixel(terrain, gx, gy, minElevation, span, gridMode, materialFields);
      if (layer.kind === 'terrain') {
        put(outputIndex, color);
        continue;
      }
      if (layer.kind === 'probability') {
        const value = gridMode ? sampleNearest(layer.values, gx, gy) : sampleBicubicBounded(layer.values, gx, gy);
        if (layer.showBlackout?.[sourceIndex] && layer.ramp !== 'uncertainty') color = mix(color, hatch(sourceIndex), 0.72 * overlayOpacity);
        if (value >= (layer.visibleThreshold ?? 0.012)) {
          const strength = layer.ramp === 'risk' ? 0.15 + clamp01(value / 0.45) * 0.58 : 0.12 + clamp01(value) * 0.62;
          color = mix(color, ramp(layer, value), strength * overlayOpacity);
        } else color = mix(color, [21, 28, 23, 255], 0.2 * overlayOpacity);
        put(outputIndex, color);
        continue;
      }
      if (layer.kind === 'coverage') {
        if ((layer.coverage[sourceIndex] ?? 0) <= 0) color = mix(color, hatch(sourceIndex), 0.78 * overlayOpacity);
        else color = mix(color, (layer.conflict?.[sourceIndex] ?? 0) > 0.5 ? [230, 155, 44, 255] : reliabilityRamp(sampleBilinear(layer.reliability, gx, gy)), 0.62 * overlayOpacity);
        put(outputIndex, color);
        continue;
      }
      if (layer.kind === 'thermal') {
        if ((layer.coverage[sourceIndex] ?? 0) <= 0) color = mix(color, hatch(sourceIndex), 0.76 * overlayOpacity);
        else color = mix(color, riskRamp(sampleBicubicBounded(layer.thermal, gx, gy)), clamp01(sampleBicubicBounded(layer.thermal, gx, gy)) * 0.72 * overlayOpacity);
        put(outputIndex, color);
        continue;
      }
      const active = gridMode ? sampleNearest(layer.active, gx, gy) : sampleBicubicBounded(layer.active, gx, gy);
      const burned = gridMode ? sampleNearest(layer.burned, gx, gy) : sampleBicubicBounded(layer.burned, gx, gy);
      const suppression = layer.suppression ? sampleBicubicBounded(layer.suppression, gx, gy) : 0;
      if (burned > 0.18) color = mix(color, [62, 45, 38, 255], clamp01(burned) * 0.78 * overlayOpacity);
      if (active > 0.08) color = mix(color, [238, 75, 31, 255], clamp01(active * 1.5) * 0.82 * overlayOpacity);
      if (suppression > 0.04) color = mix(color, [60, 180, 207, 255], clamp01(suppression) * 0.68 * overlayOpacity);
      if (layer.showUnavailable && (layer.coverage?.[sourceIndex] ?? 0) <= 0 && active <= 0.08 && burned <= 0.18) color = mix(color, hatch(sourceIndex), 0.7 * overlayOpacity);
      put(outputIndex, color);
    }
  }
  return { image, resolution, generatedMs: performance.now() - started };
}
