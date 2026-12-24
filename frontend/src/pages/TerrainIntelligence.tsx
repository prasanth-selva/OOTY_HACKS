import { lazy, Suspense, useMemo, useState } from 'react';
import { Box, Grid3X3, Map as MapIcon, Mountain, PanelRightClose, PanelRightOpen } from 'lucide-react';
import { GridCanvas, type GridLayer } from '../components/GridCanvas';
import { CellInspector, Legend, type InspectorRow } from '../components/CellInspector';
import { Badge, Button, Card, ErrorState, InfoNote, LoadingState, PageHeader, Select } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../lib/api';
import { cellCoords, cellIdFromIndex, fmtNumber, fmtProbability } from '../lib/format';
import { LAND_COVER_NAMES } from '../lib/palette';
import { useAppStore } from '../store/useAppStore';
import type { MapMode } from '../lib/gis/types';

const Terrain3D = lazy(() => import('../components/Terrain3D'));

type LayerId =
  | 'terrain'
  | 'affected'
  | 'active'
  | 'risk30'
  | 'risk60'
  | 'coverage'
  | 'uncertainty'
  | 'thermal';

const LAYER_OPTIONS: { id: LayerId; label: string; description: string; legend: { color: string; label: string; pattern?: 'hatch' }[] }[] = [
  {
    id: 'terrain',
    label: 'Terrain · land cover + hillshade',
    description: 'Land cover colour shaded by elevation gradient. Rock is unburnable.',
    legend: [
      { color: '#2e6848', label: 'Forest' },
      { color: '#68683a', label: 'Shrub' },
      { color: '#807e42', label: 'Grass' },
      { color: '#585c64', label: 'Rock (unburnable)' },
    ],
  },
  {
    id: 'affected',
    label: 'Reconstructed cumulative affected',
    description: 'Availability-safe reconstructed cumulative affected probability.',
    legend: [
      { color: '#ffb020', label: 'Low probability' },
      { color: '#ff6b2c', label: 'High probability' },
      { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
    ],
  },
  {
    id: 'active',
    label: 'Reconstructed active burning',
    description: 'Availability-safe reconstructed active burning probability.',
    legend: [
      { color: '#ffb020', label: 'Low probability' },
      { color: '#ff6b2c', label: 'High probability' },
      { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
    ],
  },
  {
    id: 'risk60',
    label: 'Forecast · 60-minute new spread',
    description: 'Probability that an unaffected cell becomes affected within 60 minutes.',
    legend: [
      { color: '#c98c1f', label: 'Moderate risk' },
      { color: '#ff6b2c', label: 'High risk' },
      { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
    ],
  },
  {
    id: 'risk30',
    label: 'Forecast · 30-minute new spread',
    description: 'Probability that an unaffected cell becomes affected within 30 minutes.',
    legend: [
      { color: '#c98c1f', label: 'Moderate risk' },
      { color: '#ff6b2c', label: 'High risk' },
      { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
    ],
  },
  {
    id: 'coverage',
    label: 'Sensor coverage & reliability',
    description: 'Observed cells coloured by mean source reliability; no-observation cells use neutral hatch.',
    legend: [
      { color: '#2f9e6e', label: 'Observed · high reliability' },
      { color: '#ffb020', label: 'Conflicting sources' },
      { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
    ],
  },
  {
    id: 'uncertainty',
    label: 'State uncertainty',
    description: 'Combines low observation confidence with source conflict.',
    legend: [
      { color: '#3a3e50', label: 'Low uncertainty' },
      { color: '#8b8ac8', label: 'High uncertainty' },
    ],
  },
  {
    id: 'thermal',
    label: 'Raw thermal evidence',
    description: 'Reliability-weighted raw thermal evidence before spatial reconstruction.',
    legend: [
      { color: '#ffb020', label: 'Thermal evidence' },
      { color: '#4b5563', label: 'No observation', pattern: 'hatch' },
    ],
  },
];

export function TerrainIntelligence() {
  const scenarioId = useAppStore((state) => state.scenarioId);
  const cutoffStep = useAppStore((state) => state.cutoffStep);
  const resources = useAppStore((state) => state.resources);
  const [layerId, setLayerId] = useState<LayerId>('terrain');
  const [mapMode, setMapMode] = useState<MapMode>('gis');
  const [panelOpen, setPanelOpen] = useState(true);
  const [selected, setSelected] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const [showStaging, setShowStaging] = useState(false);

  const terrain = useApi(() => api.terrain(), []);
  const blackout = useApi(() => api.blackout(scenarioId, cutoffStep), [scenarioId, cutoffStep]);
  const forecast = useApi(() => api.forecast(scenarioId, cutoffStep), [scenarioId, cutoffStep]);

  const layer = useMemo<GridLayer>(() => {
    if (layerId === 'terrain') return { kind: 'terrain' };
    if (!blackout.data) return { kind: 'terrain' };
    const b = blackout.data.cells;
    if (layerId === 'coverage') {
      return { kind: 'coverage', coverage: b.sensor_coverage, reliability: b.sensor_reliability, conflict: b.sensor_conflict };
    }
    if (layerId === 'uncertainty') {
      return { kind: 'probability', values: b.uncertainty, ramp: 'uncertainty', visibleThreshold: 0 };
    }
    if (layerId === 'thermal') {
      return { kind: 'thermal', thermal: b.thermal_current, coverage: b.sensor_coverage };
    }
    if ((layerId === 'risk30' || layerId === 'risk60') && forecast.data) {
      return {
        kind: 'probability',
        values:
          layerId === 'risk30'
            ? forecast.data.cells.probability_new_affected_30m
            : forecast.data.cells.probability_new_affected_60m,
        ramp: 'risk',
        showBlackout: b.blackout_mask,
        visibleThreshold: 0.012,
      };
    }
    return {
      kind: 'probability',
      values: layerId === 'active' ? b.active_probability : b.affected_probability,
      ramp: 'ember',
      showBlackout: b.blackout_mask,
      visibleThreshold: 0.012,
    };
  }, [blackout.data, forecast.data, layerId]);

  const stagingUnits = useMemo(() => {
    if (!showStaging) return [];
    return resources.map((resource) => {
      const index = Number(resource.start_cell.slice(1));
      return {
        unit_id: resource.unit_id,
        status: 'available',
        cell_index: index,
        cell_id: resource.start_cell,
        x: index % 64,
        y: Math.floor(index / 64),
        start_cell: resource.start_cell,
        speed_m_per_min: resource.speed_m_per_min,
        capacity_cells: resource.capacity_cells,
        remaining_capacity: resource.capacity_cells,
        cooldown_min: resource.cooldown_min,
        cooldown_steps_left: 0,
        target: null,
        route: [],
        travel_distance_m: 0,
        treated_cells: 0,
        explanation: 'Staging position from the supplied resource table.',
      };
    });
  }, [resources, showStaging]);

  const rows = useMemo<InspectorRow[]>(() => {
    if (selected === null || !terrain.data || !blackout.data) return [];
    const index = selected;
    const b = blackout.data.cells;
    const f = forecast.data?.cells;
    return [
      { label: 'Land cover', value: LAND_COVER_NAMES[terrain.data.land_cover[index]] ?? 'Unknown' },
      { label: 'Burnable', value: terrain.data.burnable[index] ? 'Yes' : 'No (rock)' },
      { label: 'Elevation', value: `${fmtNumber(terrain.data.elevation_m[index], 0)} m` },
      { label: 'Slope', value: `${fmtNumber(terrain.data.slope_deg[index], 1)}°` },
      { label: 'Fuel density', value: fmtProbability(terrain.data.fuel_density[index], 2) },
      { label: 'Fuel moisture', value: fmtProbability(terrain.data.fuel_moisture[index], 2) },
      { label: 'Active burning p', value: fmtProbability(b.active_probability[index]), tone: 'ember' },
      { label: 'Cumulative affected p', value: fmtProbability(b.affected_probability[index]), tone: 'amber' },
      { label: 'New spread 30 min', value: f ? fmtProbability(f.probability_new_affected_30m[index]) : '—', tone: 'amber' },
      { label: 'New spread 60 min', value: f ? fmtProbability(f.probability_new_affected_60m[index]) : '—', tone: 'amber' },
      { label: 'Sensor coverage', value: b.sensor_coverage[index] > 0 ? 'Observed' : 'No observation', tone: b.sensor_coverage[index] > 0 ? 'cyan' : 'default' },
      { label: 'Source reliability', value: fmtProbability(b.sensor_reliability[index], 2) },
      { label: 'Source conflict', value: fmtProbability(b.sensor_conflict[index], 2) },
      { label: 'Uncertainty', value: fmtProbability(b.uncertainty[index], 2) },
    ];
  }, [blackout.data, forecast.data, selected, terrain.data]);

  const activeOption = LAYER_OPTIONS.find((option) => option.id === layerId) ?? LAYER_OPTIONS[0];

  if (terrain.loading && !terrain.data) return <LoadingState label="Loading terrain grid…" />;
  if (terrain.error && !terrain.data) {
    return <ErrorState message={terrain.error} onRetry={terrain.reload} offline={terrain.offline} />;
  }
  if (!terrain.data) return null;
  const terrainData = terrain.data;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Interactive Terrain Intelligence"
        description="Inspect the 64 × 64 terrain grid, reconstructed fire state, forecast risk, observation quality, and unit staging. 2D and 3D views share the same data."
        tag={<Badge tone="cyan">{scenarioId} · step {cutoffStep}</Badge>}
      />

      <div className={`grid gap-4 ${panelOpen ? 'xl:grid-cols-[minmax(0,1fr)_320px]' : ''}`}>
        <Card
          title={activeOption.label}
          subtitle={activeOption.description}
          icon={<Mountain className="h-4 w-4" />}
          action={<Button size="sm" variant="ghost" onClick={() => setPanelOpen((value) => !value)} aria-label={panelOpen ? 'Collapse intelligence panel' : 'Open intelligence panel'}>{panelOpen ? <PanelRightClose className="h-3.5 w-3.5" /> : <PanelRightOpen className="h-3.5 w-3.5" />}{panelOpen ? 'Hide panel' : 'Intelligence'}</Button>}
        >
          <div className="space-y-3 p-4">
            <div className="relative">
              <div className="absolute left-1/2 top-2 z-30 flex max-w-[calc(100%-100px)] -translate-x-1/2 items-center gap-1 rounded-lg border border-white/10 bg-[#101710]/94 p-1 shadow-xl backdrop-blur">
                <Button size="sm" variant={mapMode === 'gis' ? 'primary' : 'ghost'} onClick={() => setMapMode('gis')} aria-pressed={mapMode === 'gis'}><MapIcon className="h-3.5 w-3.5" /> GIS</Button>
                <Button size="sm" variant={mapMode === 'twin' ? 'primary' : 'ghost'} onClick={() => setMapMode('twin')} aria-pressed={mapMode === 'twin'}><Box className="h-3.5 w-3.5" /> 3D</Button>
                <Button size="sm" variant={mapMode === 'grid' ? 'primary' : 'ghost'} onClick={() => setMapMode('grid')} aria-pressed={mapMode === 'grid'}><Grid3X3 className="h-3.5 w-3.5" /> Grid</Button>
                <Select value={layerId} onChange={(event) => setLayerId(event.target.value as LayerId)} aria-label="Map layer" className="hidden h-8 max-w-[230px] text-xs md:block">
                  {LAYER_OPTIONS.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
                </Select>
              </div>
            {mapMode === 'twin' ? (
              <Suspense
                fallback={
                  <div className="flex aspect-square items-center justify-center rounded-lg border border-ink-700 text-sm text-slate-500">
                    Loading 3D terrain…
                  </div>
                }
              >
                <Terrain3D terrain={terrainData} layer={layer} label={activeOption.label} units={stagingUnits} />
              </Suspense>
            ) : (
              <GridCanvas
                layer={layer}
                terrain={terrainData}
                units={stagingUnits}
                selectedIndex={selected}
                onSelect={setSelected}
                onHover={setHovered}
                label={`Terrain intelligence map: ${activeOption.label}`}
                scientificGrid={mapMode === 'grid'}
              />
            )}
            </div>
            <Select value={layerId} onChange={(event) => setLayerId(event.target.value as LayerId)} aria-label="Mobile map layer" className="h-9 w-full text-xs md:hidden">
              {LAYER_OPTIONS.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
            </Select>
            <div className="flex flex-wrap items-end justify-between gap-3">
              <Legend items={activeOption.legend} title="Legend" />
              {layerId === 'terrain' && (
                <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-400">
                  <input
                    type="checkbox"
                    checked={showStaging}
                    onChange={(event) => setShowStaging(event.target.checked)}
                    className="h-3.5 w-3.5 accent-[#38bdf8]"
                  />
                  Show unit staging positions
                </label>
              )}
            </div>
            <InfoNote tone="info">
              Zoom with the mouse wheel or + / − keys. Drag to pan. Double-click or press 0 to reset the view.
              {mapMode === 'twin' && ' 3D view uses a bounded interpolated mesh and preserves the same selected scientific layer.'}
            </InfoNote>
          </div>
        </Card>

        {panelOpen && <div className="space-y-4 max-xl:rounded-lg max-xl:border max-xl:border-ink-700 max-xl:bg-ink-900/95">
          <Card title="Cell inspection" icon={<Mountain className="h-4 w-4" />}>
            <div className="p-4">
              <CellInspector
                index={selected ?? hovered}
                rows={rows}
                emptyHint="Click a cell on the map, or focus the map and use the arrow keys."
                footer={
                  selected !== null
                    ? `Cell ${cellIdFromIndex(selected)} at ${cellCoords(selected).x_m} m E, ${cellCoords(selected).y_m} m N (100 m cell).`
                    : undefined
                }
              />
            </div>
          </Card>
          <Card title="Layer coverage" icon={<Mountain className="h-4 w-4" />}>
            <div className="space-y-2 p-4 text-xs text-slate-400">
              <div className="flex justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span>Observed cells</span>
                <span className="mono text-slate-200">{blackout.data?.summary.observed_cells ?? '—'}</span>
              </div>
              <div className="flex justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span>No-observation cells</span>
                <span className="mono text-slate-200">{blackout.data?.summary.blackout_cells ?? '—'}</span>
              </div>
              <div className="flex justify-between rounded-md bg-ink-800/60 px-3 py-2">
                <span>Forecast mean 60-min spread</span>
                <span className="mono text-amberrisk-soft">
                  {forecast.data ? `${(forecast.data.summary.mean_new_affected_60m * 100).toFixed(2)}%` : '—'}
                </span>
              </div>
            </div>
          </Card>
        </div>}
      </div>
    </div>
  );
}
