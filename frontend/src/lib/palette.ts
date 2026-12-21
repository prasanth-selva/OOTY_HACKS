export type RGBA = [number, number, number, number];

export function clamp01(value: number): number {
  if (Number.isNaN(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function mix(a: RGBA, b: RGBA, t: number): RGBA {
  const k = clamp01(t);
  return [
    Math.round(a[0] + (b[0] - a[0]) * k),
    Math.round(a[1] + (b[1] - a[1]) * k),
    Math.round(a[2] + (b[2] - a[2]) * k),
    Math.round(a[3] + (b[3] - a[3]) * k),
  ];
}

const EMBER_LOW: RGBA = [255, 176, 32, 255];
const EMBER_MID: RGBA = [255, 107, 44, 255];
const EMBER_HIGH: RGBA = [255, 236, 214, 255];
export const UNAVAILABLE: RGBA = [58, 64, 74, 255];
export const UNAVAILABLE_DARK: RGBA = [40, 45, 54, 255];

export function emberRamp(probability: number): RGBA {
  const p = clamp01(probability);
  if (p <= 0) return [255, 107, 44, 0];
  if (p < 0.5) return mix(EMBER_LOW, EMBER_MID, p / 0.5);
  return mix(EMBER_MID, EMBER_HIGH, (p - 0.5) / 0.5);
}

export function riskRamp(probability: number): RGBA {
  const p = clamp01(probability);
  if (p <= 0) return [255, 176, 32, 0];
  if (p < 0.5) {
    return [Math.round(120 + 135 * (p / 0.5)), Math.round(70 + 70 * (p / 0.5)), 20, Math.round(40 + 180 * (p / 0.5))];
  }
  const t = (p - 0.5) / 0.5;
  return [255, Math.round(140 - 36 * t), Math.round(40 - 30 * t), Math.round(220 + 35 * t)];
}

export function cyanRamp(value: number): RGBA {
  const v = clamp01(value);
  return [Math.round(14 + 42 * v), Math.round(116 + 73 * v), Math.round(144 + 104 * v), Math.round(30 + 200 * v)];
}

export function uncertaintyRamp(value: number): RGBA {
  const v = clamp01(value);
  // Neutral tactical violet-to-slate ramp so uncertainty is distinct from fire colours.
  return [Math.round(58 + 90 * v), Math.round(62 + 70 * v), Math.round(80 + 110 * v), Math.round(90 + 140 * v)];
}

export function reliabilityRamp(value: number): RGBA {
  const v = clamp01(value);
  return [Math.round(180 - 150 * v), Math.round(70 + 120 * v), Math.round(90 + 30 * v), 230];
}

// Hillshade palette used by the terrain layer.
const LAND_COVER_COLORS: Record<number, [number, number, number]> = {
  0: [46, 104, 72], // forest
  1: [104, 104, 58], // shrub
  2: [128, 126, 66], // grass
  3: [88, 92, 100], // rock
};

export function terrainColor(
  index: number,
  elevation: number[],
  landCover: number[],
  burnable: number[],
): RGBA {
  const row = Math.floor(index / 64);
  const col = index % 64;
  const current = elevation[index] ?? 0;
  const east = col < 63 ? elevation[index + 1] ?? current : current;
  const north = row < 63 ? elevation[index + 64] ?? current : current;
  // Light from north-west; approximate hillshade from local gradient.
  const dzdx = (east - current) / 100;
  const dzdy = (north - current) / 100;
  const normalLength = Math.sqrt(dzdx * dzdx + dzdy * dzdy + 1);
  const shade = Math.min(1.45, Math.max(0.55, (1 + 0.8 * (-dzdx * 0.6 - dzdy * 0.6)) / normalLength * 1.15));
  const cover = LAND_COVER_COLORS[landCover[index] ?? 0] ?? LAND_COVER_COLORS[0];
  if (!burnable[index]) {
    return [Math.round(96 * shade), Math.round(100 * shade), Math.round(110 * shade), 255];
  }
  return [
    Math.round(Math.min(255, cover[0] * shade)),
    Math.round(Math.min(255, cover[1] * shade)),
    Math.round(Math.min(255, cover[2] * shade)),
    255,
  ];
}

export const LAND_COVER_NAMES: Record<number, string> = {
  0: 'Forest',
  1: 'Shrub',
  2: 'Grass',
  3: 'Rock (unburnable)',
};
