import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useAppStore } from '../store/useAppStore';
import type { TerrainPayload, UnitState } from '../lib/types';
import { cn } from '../lib/cn';
import {
  UNAVAILABLE,
  UNAVAILABLE_DARK,
  cyanRamp,
  emberRamp,
  reliabilityRamp,
  riskRamp,
  terrainColor,
  uncertaintyRamp,
  type RGBA,
} from '../lib/palette';

export type GridLayer =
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

const GRID = 64;
const CELLS = GRID * GRID;

interface View {
  scale: number;
  tx: number;
  ty: number;
}
const DEFAULT_VIEW: View = { scale: 1, tx: 0, ty: 0 };

function rampColor(ramp: 'ember' | 'risk' | 'cyan' | 'uncertainty' | 'reliability', value: number): RGBA {
  switch (ramp) {
    case 'ember':
      return emberRamp(value);
    case 'risk':
      return riskRamp(value);
    case 'cyan':
      return cyanRamp(value);
    case 'uncertainty':
      return uncertaintyRamp(value);
    case 'reliability':
      return reliabilityRamp(value);
  }
}

function hatchColor(index: number): RGBA {
  const row = Math.floor(index / GRID);
  const col = index % GRID;
  return (row + col) % 4 < 2 ? UNAVAILABLE : UNAVAILABLE_DARK;
}

function shade(color: RGBA, factor: number, alpha = 255): RGBA {
  return [
    Math.round(color[0] * factor),
    Math.round(color[1] * factor),
    Math.round(color[2] * factor),
    alpha,
  ];
}

function buildImage(layer: GridLayer, terrain: TerrainPayload | null): ImageData | null {
  if (!terrain) return null;
  const image = new ImageData(GRID, GRID);
  const data = image.data;
  const put = (index: number, color: RGBA) => {
    const offset = index * 4;
    data[offset] = color[0];
    data[offset + 1] = color[1];
    data[offset + 2] = color[2];
    data[offset + 3] = color[3];
  };
  for (let index = 0; index < CELLS; index += 1) {
    const base = terrainColor(
      index,
      terrain.elevation_m,
      terrain.land_cover,
      terrain.burnable,
    );
    if (layer.kind === 'terrain') {
      put(index, base);
      continue;
    }
    if (layer.kind === 'probability') {
      const threshold = layer.visibleThreshold ?? 0.012;
      const value = layer.values[index] ?? 0;
      let color: RGBA = shade(base, 0.52, 255);
      if (layer.showBlackout && layer.showBlackout[index] && layer.ramp !== 'uncertainty') {
        color = hatchColor(index);
      }
      if (value >= threshold) {
        const ramp = rampColor(layer.ramp, value);
        const strength = Math.min(1, Math.max(0.25, value / (layer.ramp === 'risk' ? 0.3 : 0.8)));
        color = [
          Math.round(color[0] * (1 - strength) + ramp[0] * strength),
          Math.round(color[1] * (1 - strength) + ramp[1] * strength),
          Math.round(color[2] * (1 - strength) + ramp[2] * strength),
          255,
        ];
      }
      put(index, color);
      continue;
    }
    if (layer.kind === 'coverage') {
      if (layer.coverage[index] > 0) {
        const reliability = layer.reliability[index] ?? 0;
        const color = reliabilityRamp(reliability);
        const conflict = layer.conflict && layer.conflict[index] > 0.5;
        put(index, conflict ? [255, 176, 32, 255] : color);
      } else {
        put(index, hatchColor(index));
      }
      continue;
    }
    if (layer.kind === 'thermal') {
      if (layer.coverage[index] <= 0) {
        put(index, hatchColor(index));
        continue;
      }
      const value = layer.thermal[index] ?? 0;
      const baseDim = shade(base, 0.42);
      if (value <= 0.01) {
        put(index, baseDim);
      } else {
        const color = riskRamp(Math.min(1, value * 1.3));
        put(index, color);
      }
      continue;
    }
    // Fire state layer from simulation or reconstruction.
    const active = (layer.active[index] ?? 0) > 0.5 || (layer.active[index] ?? 0) > 0.25;
    const burned = (layer.burned[index] ?? 0) > 0.5;
    const suppression = layer.suppression?.[index] ?? 0;
    let color: RGBA = shade(base, layer.showUnavailable ? 0.62 : 0.72);
    if (!terrain.burnable[index]) {
      color = [52, 56, 64, 255];
    }
    if (layer.showUnavailable && layer.coverage && layer.coverage[index] <= 0 && !active && !burned) {
      color = hatchColor(index);
    }
    if (burned && !active) {
      color = [88, 42, 32, 255];
    }
    if (active) {
      color = [255, 116, 52, 255];
    }
    if (suppression > 0.05) {
      const k = Math.min(1, suppression);
      color = [
        Math.round(color[0] * (1 - 0.55 * k) + 56 * 0.55 * k),
        Math.round(color[1] * (1 - 0.55 * k) + 189 * 0.55 * k),
        Math.round(color[2] * (1 - 0.55 * k) + 248 * 0.55 * k),
        255,
      ];
    }
    put(index, color);
  }
  return image;
}

interface GridCanvasProps {
  layer: GridLayer;
  terrain: TerrainPayload | null;
  units?: UnitState[];
  selectedIndex?: number | null;
  focusIndex?: number | null;
  interactive?: boolean;
  showRoutes?: boolean;
  label: string;
  className?: string;
  onSelect?: (index: number) => void;
  onHover?: (index: number | null) => void;
}

export function GridCanvas({
  layer,
  terrain,
  units = [],
  selectedIndex = null,
  focusIndex = null,
  interactive = true,
  showRoutes = true,
  label,
  className,
  onSelect,
  onHover,
}: GridCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const offscreenRef = useRef<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [view, setView] = useState<View>(DEFAULT_VIEW);
  const dragRef = useRef<{ x: number; y: number; tx: number; ty: number; moved: boolean } | null>(null);
  const hoverFrame = useRef<number | null>(null);
  const quality = useAppStore((state) => state.quality);

  const image = useMemo(() => buildImage(layer, terrain), [layer, terrain]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(element);
    setSize({ width: element.clientWidth, height: element.clientHeight });
    return () => observer.disconnect();
  }, []);

  const geometry = useMemo(() => {
    const side = Math.min(size.width, size.height);
    const gridPixels = side * view.scale;
    const x0 = (size.width - gridPixels) / 2 + view.tx;
    const y0 = (size.height - gridPixels) / 2 + view.ty;
    return { side, gridPixels, x0, y0, cellPixels: gridPixels / GRID };
  }, [size, view]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || size.width <= 0 || size.height <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, quality === 'high' ? 2 : quality === 'balanced' ? 1.5 : 1);
    canvas.width = Math.round(size.width * dpr);
    canvas.height = Math.round(size.height * dpr);
    const context = canvas.getContext('2d');
    if (!context) return;
    context.setTransform(dpr, 0, 0, dpr, 0, 0);
    context.clearRect(0, 0, size.width, size.height);

    if (!offscreenRef.current) {
      offscreenRef.current = document.createElement('canvas');
      offscreenRef.current.width = GRID;
      offscreenRef.current.height = GRID;
    }
    const offscreen = offscreenRef.current;
    const offscreenContext = offscreen.getContext('2d');
    if (!image || !offscreenContext) {
      context.fillStyle = '#12161c';
      context.fillRect(0, 0, size.width, size.height);
      return;
    }
    offscreenContext.putImageData(image, 0, 0);
    context.imageSmoothingEnabled = false;
    context.drawImage(
      offscreen,
      0,
      0,
      GRID,
      GRID,
      geometry.x0,
      geometry.y0,
      geometry.gridPixels,
      geometry.gridPixels,
    );

    // Subtle cell grid when zoomed in.
    if (geometry.cellPixels >= 9) {
      context.strokeStyle = 'rgba(7, 9, 12, 0.28)';
      context.lineWidth = 1;
      context.beginPath();
      for (let step = 0; step <= GRID; step += 1) {
        const position = step * geometry.cellPixels;
        context.moveTo(geometry.x0 + position, geometry.y0);
        context.lineTo(geometry.x0 + position, geometry.y0 + geometry.gridPixels);
        context.moveTo(geometry.x0, geometry.y0 + position);
        context.lineTo(geometry.x0 + geometry.gridPixels, geometry.y0 + position);
      }
      context.stroke();
    }

    // Unit routes and markers.
    const centerOf = (x: number, y: number) => ({
      px: geometry.x0 + (x + 0.5) * geometry.cellPixels,
      py: geometry.y0 + (y + 0.5) * geometry.cellPixels,
    });
    if (units.length > 0) {
      for (const unit of units) {
        const origin = centerOf(unit.x, unit.y);
        if (showRoutes && unit.route.length > 0) {
          context.strokeStyle = 'rgba(56, 189, 248, 0.55)';
          context.lineWidth = Math.max(1.2, geometry.cellPixels * 0.14);
          context.setLineDash([Math.max(3, geometry.cellPixels * 0.5), Math.max(2, geometry.cellPixels * 0.35)]);
          context.beginPath();
          context.moveTo(origin.px, origin.py);
          for (const routeCell of unit.route) {
            const match = /^C(\d{4})$/.exec(routeCell);
            if (!match) continue;
            const idx = Number(match[1]);
            const point = centerOf(idx % GRID, Math.floor(idx / GRID));
            context.lineTo(point.px, point.py);
          }
          context.stroke();
          context.setLineDash([]);
        }
        if (unit.target) {
          const target = centerOf(unit.target.x, unit.target.y);
          context.strokeStyle = 'rgba(255, 176, 32, 0.9)';
          context.lineWidth = Math.max(1.2, geometry.cellPixels * 0.12);
          context.strokeRect(
            target.px - geometry.cellPixels * 0.5,
            target.py - geometry.cellPixels * 0.5,
            geometry.cellPixels,
            geometry.cellPixels,
          );
        }
        const radius = Math.max(3.5, geometry.cellPixels * 0.36);
        const cooling = unit.status === 'cooling_down';
        const suppressing = unit.status === 'suppressing';
        context.beginPath();
        context.arc(origin.px, origin.py, radius, 0, Math.PI * 2);
        context.fillStyle = cooling ? '#64748b' : suppressing ? '#e0f2fe' : '#38bdf8';
        context.fill();
        context.lineWidth = Math.max(1.2, radius * 0.28);
        context.strokeStyle = suppressing ? '#ffb020' : '#0b0d11';
        context.stroke();
        if (geometry.cellPixels >= 7 || view.scale >= 1.8) {
          context.font = `600 ${Math.max(9, Math.min(12, geometry.cellPixels * 0.5))}px ui-monospace, monospace`;
          context.fillStyle = '#e2e8f0';
          context.textAlign = 'left';
          context.textBaseline = 'bottom';
          context.fillText(unit.unit_id, origin.px + radius + 2, origin.py - radius);
        }
      }
    }

    const outline = (index: number, color: string, width: number) => {
      const row = Math.floor(index / GRID);
      const col = index % GRID;
      context.strokeStyle = color;
      context.lineWidth = width;
      context.strokeRect(
        geometry.x0 + col * geometry.cellPixels + 0.5,
        geometry.y0 + row * geometry.cellPixels + 0.5,
        geometry.cellPixels - 1,
        geometry.cellPixels - 1,
      );
    };
    if (focusIndex !== null && focusIndex >= 0 && focusIndex < CELLS) {
      outline(focusIndex, 'rgba(255, 176, 32, 0.95)', Math.max(1.5, geometry.cellPixels * 0.12));
    }
    if (selectedIndex !== null && selectedIndex >= 0 && selectedIndex < CELLS) {
      outline(selectedIndex, 'rgba(255, 255, 255, 0.95)', Math.max(1.5, geometry.cellPixels * 0.1));
    }
  }, [geometry, image, selectedIndex, focusIndex, quality, showRoutes, size, units, view.scale]);

  const cellAt = useCallback(
    (clientX: number, clientY: number): number | null => {
      const canvas = canvasRef.current;
      if (!canvas) return null;
      const rect = canvas.getBoundingClientRect();
      const px = clientX - rect.left;
      const py = clientY - rect.top;
      const col = Math.floor((px - geometry.x0) / geometry.cellPixels);
      const row = Math.floor((py - geometry.y0) / geometry.cellPixels);
      if (col < 0 || col >= GRID || row < 0 || row >= GRID) return null;
      return row * GRID + col;
    },
    [geometry],
  );

  const handlePointerDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!interactive) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      x: event.clientX,
      y: event.clientY,
      tx: view.tx,
      ty: view.ty,
      moved: false,
    };
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const index = cellAt(event.clientX, event.clientY);
    if (onHover) {
      if (hoverFrame.current === null) {
        hoverFrame.current = window.requestAnimationFrame(() => {
          hoverFrame.current = null;
          onHover(index);
        });
      }
    }
    const drag = dragRef.current;
    if (!drag || !interactive) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) drag.moved = true;
    if (drag.moved) {
      setView((current) => ({ ...current, tx: drag.tx + dx, ty: drag.ty + dy }));
    }
  };

  const handlePointerUp = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag) return;
    if (!drag.moved && interactive) {
      const index = cellAt(event.clientX, event.clientY);
      if (index !== null && onSelect) onSelect(index);
    }
  };

  const handleWheel = (event: React.WheelEvent<HTMLCanvasElement>) => {
    if (!interactive) return;
    event.preventDefault();
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    setView((current) => {
      const side = Math.min(size.width, size.height);
      const factor = event.deltaY < 0 ? 1.16 : 1 / 1.16;
      const nextScale = Math.min(12, Math.max(1, current.scale * factor));
      const oldGrid = side * current.scale;
      const oldX0 = (size.width - oldGrid) / 2 + current.tx;
      const oldY0 = (size.height - oldGrid) / 2 + current.ty;
      const gx = (px - oldX0) / oldGrid;
      const gy = (py - oldY0) / oldGrid;
      const newGrid = side * nextScale;
      const newX0 = px - gx * newGrid;
      const newY0 = py - gy * newGrid;
      return {
        scale: nextScale,
        tx: newX0 - (size.width - newGrid) / 2,
        ty: newY0 - (size.height - newGrid) / 2,
      };
    });
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLCanvasElement>) => {
    if (!interactive) return;
    const current = selectedIndex ?? 0;
    const row = Math.floor(current / GRID);
    const col = current % GRID;
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown' || event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      const nextRow = Math.min(GRID - 1, Math.max(0, row + (event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0)));
      const nextCol = Math.min(GRID - 1, Math.max(0, col + (event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0)));
      onSelect?.(nextRow * GRID + nextCol);
    } else if (event.key === '+' || event.key === '=') {
      event.preventDefault();
      setView((value) => ({ ...value, scale: Math.min(12, value.scale * 1.2) }));
    } else if (event.key === '-') {
      event.preventDefault();
      setView((value) => ({ ...value, scale: Math.max(1, value.scale / 1.2) }));
    } else if (event.key === '0' || event.key === 'Escape') {
      event.preventDefault();
      setView(DEFAULT_VIEW);
    }
  };

  return (
    <div
      ref={containerRef}
      className={cn(
        'relative aspect-square w-full select-none overflow-hidden rounded-lg border border-ink-700/70 bg-ink-950',
        className,
      )}
    >
      <canvas
        ref={canvasRef}
        role="img"
        aria-label={`${label}. Use arrow keys to move the inspected cell, plus and minus to zoom, zero to reset.`}
        tabIndex={interactive ? 0 : -1}
        className={cn('absolute inset-0 h-full w-full touch-none', interactive && 'cursor-crosshair')}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={() => onHover?.(null)}
        onWheel={handleWheel}
        onDoubleClick={() => setView(DEFAULT_VIEW)}
        onKeyDown={handleKeyDown}
      />
      {interactive && view.scale > 1.01 && (
        <button
          type="button"
          onClick={() => setView(DEFAULT_VIEW)}
          className="absolute right-2 top-2 z-10 rounded-md border border-ink-600 bg-ink-900/90 px-2 py-1 text-[10px] font-medium uppercase tracking-wider text-slate-300 hover:border-tactical/60 hover:text-tactical-soft"
        >
          Reset view · {view.scale.toFixed(1)}×
        </button>
      )}
    </div>
  );
}

