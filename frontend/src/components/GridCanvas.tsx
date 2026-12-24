import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Crosshair,
  Layers3,
  Maximize2,
  Minimize2,
  Mountain,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import type { TerrainPayload, UnitState } from '../lib/types';
import { cn } from '../lib/cn';
import { buildSurfaceImage } from '../lib/gis/surface';
import { buildTerrainContours, buildThresholdContours } from '../lib/gis/contours';
import { CELL_METRES, GRID_SIZE as GRID, type MapView, type ScientificLayer } from '../lib/gis/types';

export type GridLayer = ScientificLayer;
export type { MapView } from '../lib/gis/types';

const CELLS = GRID * GRID;
const DEFAULT_VIEW: MapView = { scale: 1, tx: 0, ty: 0 };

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
  viewState?: MapView;
  onViewChange?: (view: MapView) => void;
  scientificGrid?: boolean;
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
  viewState,
  onViewChange,
  scientificGrid = false,
}: GridCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const offscreenRef = useRef<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [localView, setLocalView] = useState<MapView>(DEFAULT_VIEW);
  const view = viewState ?? localView;
  const setView = useCallback((update: MapView | ((current: MapView) => MapView)) => {
    const next = typeof update === 'function' ? update(view) : update;
    if (!viewState) setLocalView(next);
    onViewChange?.(next);
  }, [onViewChange, view, viewState]);
  const [showGrid, setShowGrid] = useState(false);
  const [showContours, setShowContours] = useState(true);
  const [showDisplay, setShowDisplay] = useState(false);
  const [overlayOpacity, setOverlayOpacity] = useState(86);
  const [fullscreen, setFullscreen] = useState(false);
  const dragRef = useRef<{ x: number; y: number; tx: number; ty: number; moved: boolean } | null>(null);
  const pointersRef = useRef(new Map<number, { x: number; y: number }>());
  const pinchRef = useRef<{ distance: number; scale: number } | null>(null);
  const hoverFrame = useRef<number | null>(null);
  const quality = useAppStore((state) => state.quality);

  const surfaceResolution = quality === 'high' ? 1024 : quality === 'balanced' ? 512 : 256;
  const surface = useMemo(
    () => terrain ? buildSurfaceImage(terrain, layer, surfaceResolution, scientificGrid, overlayOpacity / 100) : null,
    [layer, overlayOpacity, scientificGrid, surfaceResolution, terrain],
  );
  const image = surface?.image ?? null;
  const contours = useMemo(() => {
    if (!terrain || !showContours) return [];
    if (layer.kind === 'terrain') {
      return buildTerrainContours(terrain.elevation_m).map((contour) => ({ ...contour, kind: 'elevation' as const }));
    }
    if (layer.kind === 'probability') {
      const max = Math.max(...layer.values, 0);
      const levels = max > 0.35 ? [0.1, 0.25, 0.5] : [max * 0.25, max * 0.55, max * 0.82].filter((value) => value > 0.005);
      return buildThresholdContours(layer.values, levels).map((contour) => ({ ...contour, kind: 'forecast' as const }));
    }
    if (layer.kind === 'fire') {
      return [
        ...buildThresholdContours(layer.burned, [0.5]).map((contour) => ({ ...contour, kind: 'burned' as const })),
        ...buildThresholdContours(layer.active, [0.25]).map((contour) => ({ ...contour, kind: 'active' as const })),
      ];
    }
    return [];
  }, [layer, showContours, terrain]);

  useEffect(() => {
    const onFullscreenChange = () => setFullscreen(document.fullscreenElement === containerRef.current);
    document.addEventListener('fullscreenchange', onFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange);
  }, []);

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
    }
    const offscreen = offscreenRef.current;
    const offscreenContext = offscreen.getContext('2d');
    if (!image || !offscreenContext) {
      context.fillStyle = '#12161c';
      context.fillRect(0, 0, size.width, size.height);
      return;
    }
    if (offscreen.width !== image.width || offscreen.height !== image.height) {
      offscreen.width = image.width;
      offscreen.height = image.height;
    }
    offscreenContext.putImageData(image, 0, 0);
    // The scientific source remains 64×64. Bilinear display interpolation removes
    // screen-door pixels without changing any source value or cell interaction.
    context.imageSmoothingEnabled = true;
    context.imageSmoothingQuality = quality === 'high' ? 'high' : 'medium';
    context.drawImage(
      offscreen,
      0,
      0,
      image.width,
      image.height,
      geometry.x0,
      geometry.y0,
      geometry.gridPixels,
      geometry.gridPixels,
    );

    // Data-derived elevation, probability, and fire perimeters.
    for (const contour of contours) {
      context.beginPath();
      for (const [start, end] of contour.segments) {
        context.moveTo(
          geometry.x0 + (start.x + 0.5) * geometry.cellPixels,
          geometry.y0 + (start.y + 0.5) * geometry.cellPixels,
        );
        context.lineTo(
          geometry.x0 + (end.x + 0.5) * geometry.cellPixels,
          geometry.y0 + (end.y + 0.5) * geometry.cellPixels,
        );
      }
      const color = contour.kind === 'elevation'
        ? contour.major ? 'rgba(226, 211, 164, 0.48)' : 'rgba(226, 211, 164, 0.22)'
        : contour.kind === 'forecast'
          ? contour.major ? 'rgba(255, 232, 190, 0.92)' : 'rgba(234, 155, 47, 0.62)'
          : contour.kind === 'active' ? 'rgba(255, 226, 205, 0.98)' : 'rgba(116, 71, 54, 0.82)';
      const width = contour.kind === 'elevation' ? (contour.major ? 1.15 : 0.65) : (contour.major ? 1.8 : 1.05);
      context.strokeStyle = color;
      context.lineWidth = Math.max(width, width * Math.sqrt(view.scale));
      context.lineJoin = 'round';
      context.lineCap = 'round';
      context.stroke();
      if (contour.kind === 'elevation' && contour.major && contour.segments.length > 12 && geometry.cellPixels > 6) {
        const [point] = contour.segments[Math.floor(contour.segments.length * 0.43)];
        const x = geometry.x0 + (point.x + 0.5) * geometry.cellPixels;
        const y = geometry.y0 + (point.y + 0.5) * geometry.cellPixels;
        const text = `${Math.round(contour.elevation)} m`;
        context.font = '600 9px ui-monospace, monospace';
        const textWidth = context.measureText(text).width;
        context.fillStyle = 'rgba(18, 24, 18, 0.82)';
        context.fillRect(x - 3, y - 7, textWidth + 6, 11);
        context.fillStyle = 'rgba(238, 226, 188, 0.9)';
        context.fillText(text, x, y + 2);
      }
    }

    // Optional technical cell grid; hidden by default to preserve the terrain view.
    if (showGrid || scientificGrid) {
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

    // Local metric coordinates only; the synthetic extent has no lat/lon reference.
    if (geometry.gridPixels > 320) {
      context.font = '500 9px ui-monospace, monospace';
      context.fillStyle = 'rgba(234, 229, 207, 0.72)';
      context.textAlign = 'center';
      context.textBaseline = 'bottom';
      for (const fraction of [0.25, 0.5, 0.75]) {
        context.fillText(`${Math.round(fraction * GRID * CELL_METRES)} m E`, geometry.x0 + fraction * geometry.gridPixels, geometry.y0 + geometry.gridPixels - 4);
      }
      context.save();
      context.translate(geometry.x0 + geometry.gridPixels - 5, geometry.y0 + geometry.gridPixels * 0.5);
      context.rotate(-Math.PI / 2);
      context.fillText(`${Math.round(GRID * CELL_METRES * 0.5)} m N`, 0, 0);
      context.restore();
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
        const radius = Math.max(4.5, geometry.cellPixels * 0.42);
        const cooling = unit.status === 'cooling_down';
        const suppressing = unit.status === 'suppressing';
        const nextCell = unit.route[0] ? /^C(\d{4})$/.exec(unit.route[0]) : null;
        const nextIndex = nextCell ? Number(nextCell[1]) : null;
        const next = nextIndex === null ? null : centerOf(nextIndex % GRID, Math.floor(nextIndex / GRID));
        const heading = next ? Math.atan2(next.py - origin.py, next.px - origin.px) + Math.PI / 2 : 0;
        context.save();
        context.translate(origin.px, origin.py);
        context.rotate(heading);
        context.beginPath();
        context.moveTo(0, -radius);
        context.lineTo(radius * 0.78, radius * 0.72);
        context.lineTo(0, radius * 0.46);
        context.lineTo(-radius * 0.78, radius * 0.72);
        context.closePath();
        context.fillStyle = cooling ? '#64748b' : suppressing ? '#e0f2fe' : '#38bdf8';
        context.fill();
        context.lineWidth = Math.max(1.2, radius * 0.28);
        context.strokeStyle = suppressing ? '#ffb020' : '#0b0d11';
        context.stroke();
        context.restore();
        if (cooling) {
          context.beginPath();
          context.arc(origin.px, origin.py, radius * 1.45, -Math.PI / 2, Math.PI * 1.2);
          context.strokeStyle = 'rgba(148, 163, 184, 0.9)';
          context.lineWidth = Math.max(1, radius * 0.18);
          context.stroke();
        }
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
  }, [contours, geometry, image, layer.kind, overlayOpacity, selectedIndex, focusIndex, quality, scientificGrid, showGrid, showRoutes, size, units, view.scale]);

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
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointersRef.current.size === 2) {
      const [a, b] = [...pointersRef.current.values()];
      pinchRef.current = { distance: Math.hypot(a.x - b.x, a.y - b.y), scale: view.scale };
      dragRef.current = null;
      return;
    }
    dragRef.current = {
      x: event.clientX,
      y: event.clientY,
      tx: view.tx,
      ty: view.ty,
      moved: false,
    };
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (pointersRef.current.has(event.pointerId)) pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointersRef.current.size === 2 && pinchRef.current) {
      const [a, b] = [...pointersRef.current.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      setView((current) => ({ ...current, scale: Math.min(12, Math.max(1, pinchRef.current!.scale * distance / Math.max(1, pinchRef.current!.distance))) }));
      return;
    }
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
    pointersRef.current.delete(event.pointerId);
    if (pointersRef.current.size < 2) pinchRef.current = null;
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

  const zoomBy = (factor: number) => {
    setView((current) => ({ ...current, scale: Math.min(12, Math.max(1, current.scale * factor)) }));
  };

  const toggleFullscreen = async () => {
    const element = containerRef.current;
    if (!element) return;
    if (document.fullscreenElement === element) await document.exitFullscreen();
    else if (element.requestFullscreen) await element.requestFullscreen();
  };

  const mapButton = 'flex h-8 w-8 items-center justify-center rounded-md border border-white/10 bg-[#111812]/90 text-slate-200 shadow-lg backdrop-blur transition hover:border-[#c6b27a]/60 hover:text-[#f3e8c2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tactical';

  return (
    <div
      ref={containerRef}
      data-surface-ms={surface?.generatedMs.toFixed(1)}
      data-surface-resolution={surface?.resolution}
      className={cn(
        'relative h-[min(62vh,560px)] min-h-[360px] w-full select-none overflow-hidden rounded-lg border border-[#59604d]/70 bg-[#0d120f] shadow-[inset_0_0_60px_rgba(0,0,0,0.35)] sm:h-[min(68vh,760px)]',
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
        onPointerCancel={handlePointerUp}
        onPointerLeave={() => onHover?.(null)}
        onWheel={handleWheel}
        onDoubleClick={() => setView(DEFAULT_VIEW)}
        onKeyDown={handleKeyDown}
      />
      <div className="absolute left-2 top-2 z-20 flex flex-col gap-1.5" aria-label="Map controls">
        <button type="button" className={mapButton} onClick={() => zoomBy(1.25)} aria-label="Zoom in" title="Zoom in">
          <ZoomIn className="h-4 w-4" />
        </button>
        <button type="button" className={mapButton} onClick={() => zoomBy(0.8)} aria-label="Zoom out" title="Zoom out">
          <ZoomOut className="h-4 w-4" />
        </button>
        <button type="button" className={mapButton} onClick={() => setView(DEFAULT_VIEW)} aria-label="Reset map view" title="Reset view">
          <RotateCcw className="h-4 w-4" />
        </button>
        <button
          type="button"
          className={cn(mapButton, showDisplay && 'border-[#c6b27a]/70 text-[#f3e8c2]')}
          onClick={() => setShowDisplay((value) => !value)}
          aria-label="Map display settings"
          aria-expanded={showDisplay}
          title="Map display settings"
        >
          <Layers3 className="h-4 w-4" />
        </button>
        <button type="button" className={mapButton} onClick={toggleFullscreen} aria-label={fullscreen ? 'Exit fullscreen' : 'Enter fullscreen'} title="Fullscreen">
          {fullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
        </button>
      </div>
      {showDisplay && (
        <div className="absolute left-12 top-2 z-20 w-48 rounded-lg border border-[#66705a]/70 bg-[#101710]/95 p-3 text-xs text-slate-200 shadow-2xl backdrop-blur-md">
          <div className="mb-3 flex items-center gap-2 font-semibold uppercase tracking-[0.16em] text-[#d8c994]">
            <Mountain className="h-3.5 w-3.5" /> Display
          </div>
          <label className="mb-2 flex items-center justify-between gap-3">
            <span>Elevation contours</span>
            <input type="checkbox" checked={showContours} onChange={(event) => setShowContours(event.target.checked)} className="accent-[#c6b27a]" />
          </label>
          <label className="mb-3 flex items-center justify-between gap-3">
            <span>100 m grid</span>
            <input type="checkbox" checked={showGrid || scientificGrid} disabled={scientificGrid} onChange={(event) => setShowGrid(event.target.checked)} className="accent-[#c6b27a]" />
          </label>
          <label className="block text-[11px] text-slate-400">
            Overlay opacity · {overlayOpacity}%
            <input
              type="range"
              min="35"
              max="100"
              value={overlayOpacity}
              onChange={(event) => setOverlayOpacity(Number(event.target.value))}
              className="mt-1 w-full accent-[#e85d2a]"
            />
          </label>
        </div>
      )}
      <div className="pointer-events-none absolute right-3 top-3 z-10 flex flex-col items-center text-[#eee6c8] drop-shadow-md" aria-hidden="true">
        <Crosshair className="h-5 w-5" />
        <span className="mt-0.5 text-[9px] font-bold tracking-[0.18em]">N</span>
      </div>
      <div className="pointer-events-none absolute bottom-3 left-3 z-10 rounded-md border border-white/10 bg-[#0c120d]/80 px-2 py-1.5 text-[9px] uppercase tracking-[0.12em] text-slate-300 backdrop-blur">
        <div className="mb-1 h-px border-x border-[#eee6c8] bg-[#eee6c8]" style={{ width: Math.max(28, Math.min(110, geometry.cellPixels * 10)) }} />
        1 km · source cells {CELL_METRES} m
      </div>
      <div className="pointer-events-none absolute bottom-3 right-3 z-10 rounded bg-[#0c120d]/75 px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-slate-400 backdrop-blur">
        {scientificGrid ? 'Scientific grid' : 'GIS terrain'} · {view.scale.toFixed(1)}× · {surfaceResolution}px
      </div>
    </div>
  );
}

