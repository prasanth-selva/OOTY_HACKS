export const GRID_SIZE = 64;
export const CELL_METRES = 100;
export const EXTENT_METRES = GRID_SIZE * CELL_METRES;

export type ScientificLayer =
  | { kind: 'terrain' }
  | {
      kind: 'probability';
      values: number[];
      ramp: 'ember' | 'risk' | 'cyan' | 'uncertainty' | 'reliability';
      showBlackout?: number[];
      visibleThreshold?: number;
    }
  | {
      kind: 'fire';
      active: number[];
      burned: number[];
      suppression?: number[];
      coverage?: number[];
      showUnavailable?: boolean;
    }
  | { kind: 'coverage'; coverage: number[]; reliability: number[]; conflict?: number[] }
  | { kind: 'thermal'; thermal: number[]; coverage: number[] };

export interface MapView {
  scale: number;
  tx: number;
  ty: number;
}

export type MapMode = 'gis' | 'twin' | 'grid';
