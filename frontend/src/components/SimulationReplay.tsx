import { useMemo, useState } from 'react';
import { Activity, Clock, Flame, Gauge, Route, Shield, Users } from 'lucide-react';
import { GridCanvas, type GridLayer } from './GridCanvas';
import { CellInspector, Legend, type InspectorRow } from './CellInspector';
import { WindCompass } from './WindCompass';
import { Badge, Card, Stat } from './ui';
import type { TerrainPayload, TraceStep, UnitState } from '../lib/types';
import { cellIdFromIndex, fmtDistance, fmtMinutes, fmtNumber, fmtProbability, statusLabel } from '../lib/format';

function statusTone(status: string): 'cyan' | 'amber' | 'forest' | 'neutral' | 'ember' {
  switch (status) {
    case 'suppressing':
      return 'cyan';
    case 'traveling':
    case 'assigned':
      return 'amber';
    case 'cooling_down':
      return 'neutral';
    case 'available':
      return 'forest';
    default:
      return 'neutral';
  }
}

export function SimulationReplay({
  terrain,
  traceStep,
  units,
  selectedUnitId,
  onSelectUnit,
  initialAffected,
  objective,
}: {
  terrain: TerrainPayload | null;
  traceStep: TraceStep | null;
  units: UnitState[];
  selectedUnitId: string | null;
  onSelectUnit: (unitId: string | null) => void;
  initialAffected: number;
  objective?: {
    protectedCells: number;
    initialAffected: number;
    horizonSteps: number;
  };
}) {
  const [selectedCell, setSelectedCell] = useState<number | null>(null);

  const layer = useMemo<GridLayer>(() => {
    if (!traceStep) return { kind: 'terrain' };
    return {
      kind: 'fire',
      active: traceStep.active,
      burned: traceStep.burned,
      suppression: traceStep.suppression,
    };
  }, [traceStep]);

  const selectedUnit = units.find((unit) => unit.unit_id === selectedUnitId) ?? null;

  const rows = useMemo<InspectorRow[]>(() => {
    if (selectedCell === null || !traceStep || !terrain) return [];
    const index = selectedCell;
    const active = traceStep.active[index] > 0.5;
    const burned = traceStep.burned[index] > 0.5;
    const suppression = traceStep.suppression[index] ?? 0;
    const state = active ? 'Actively burning' : burned ? 'Burned (cumulative affected)' : suppression > 0.05 ? 'Protected · containment active' : terrain.burnable[index] ? 'Unaffected' : 'Unburnable rock';
    return [
      { label: 'State', value: state, tone: active ? 'ember' : burned ? 'amber' : 'forest' },
      { label: 'Suppression level', value: fmtProbability(suppression, 2), tone: suppression > 0.05 ? 'cyan' : 'default' },
      { label: 'Land cover', value: ['Forest', 'Shrub', 'Grass', 'Rock'][terrain.land_cover[index]] ?? 'Unknown' },
      { label: 'Elevation', value: `${fmtNumber(terrain.elevation_m[index], 0)} m` },
      { label: 'Slope', value: `${fmtNumber(terrain.slope_deg[index], 1)}°` },
      { label: 'Fuel moisture', value: fmtProbability(terrain.fuel_moisture[index], 2) },
    ];
  }, [selectedCell, terrain, traceStep]);

  const metrics = traceStep?.metrics;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Active burning cells"
          value={fmtNumber(metrics?.active_cells ?? 0)}
          hint={selectedUnit ? 'Selected unit is moving toward its assigned sector.' : 'Click a unit marker to inspect its decision.'}
          tone="ember"
          icon={<Flame className="h-4 w-4" />}
        />
        <Stat
          label="Cumulative affected"
          value={fmtNumber(metrics?.affected_cells ?? 0)}
          hint={`${fmtNumber(initialAffected)} at simulation start`}
          tone="amber"
          icon={<Gauge className="h-4 w-4" />}
        />
        <Stat
          label="Newly affected"
          value={fmtNumber(metrics?.newly_affected ?? 0)}
          hint="Unaffected at start and affected now"
          icon={<Activity className="h-4 w-4" />}
        />
        <Stat
          label="Suppressed cells (layer)"
          value={fmtNumber(metrics?.suppressed_cells ?? 0)}
          hint="Cells with active containment above 5%"
          tone="cyan"
          icon={<Shield className="h-4 w-4" />}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card title="Fire progression & units" subtitle="Ember = active fire · dark rust = burned · cyan tint = containment · cyan markers = units">
          <div className="space-y-3 p-4">
            <GridCanvas
              layer={layer}
              terrain={terrain}
              units={units}
              selectedIndex={selectedCell}
              onSelect={(index) => {
                setSelectedCell(index);
                const unit = units.find((item) => item.x === index % 64 && item.y === Math.floor(index / 64));
                onSelectUnit(unit ? unit.unit_id : null);
              }}
              label="Simulation fire progression map"
            />
            <div className="flex flex-wrap items-end justify-between gap-3">
              <Legend
                title="Legend"
                items={[
                  { color: '#ff7434', label: 'Active fire' },
                  { color: '#582a20', label: 'Burned / affected' },
                  { color: '#38bdf8', label: 'Unit & containment' },
                  { color: '#ffb020', label: 'Assigned target' },
                  { color: '#2e6848', label: 'Unaffected terrain' },
                ]}
              />
              {objective && (
                <div className="text-[11px] text-slate-500">
                  Protected burnable cells: <span className="mono text-forest-soft">{fmtNumber(objective.protectedCells)}</span>
                </div>
              )}
            </div>
          </div>
        </Card>

        <div className="space-y-4">
          {metrics && (
            <Card title="Wind & step conditions" icon={<Clock className="h-4 w-4" />}>
              <div className="space-y-3 p-4">
                <WindCompass direction={metrics.wind_from_deg} speed={metrics.wind_speed_ms} size={84} />
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-md bg-ink-800/60 px-2.5 py-1.5">
                    <span className="text-slate-500">Temp </span>
                    <span className="mono text-slate-200">{metrics.temp_c.toFixed(1)} °C</span>
                  </div>
                  <div className="rounded-md bg-ink-800/60 px-2.5 py-1.5">
                    <span className="text-slate-500">RH </span>
                    <span className="mono text-slate-200">{(metrics.humidity_fraction * 100).toFixed(0)}%</span>
                  </div>
                </div>
              </div>
            </Card>
          )}

          <Card title="Unit decision" icon={<Users className="h-4 w-4" />}>
            <div className="space-y-3 p-4">
              {selectedUnit ? (
                <>
                  <div className="flex items-center justify-between gap-2">
                    <span className="mono text-lg font-semibold text-tactical-soft">{selectedUnit.unit_id}</span>
                    <Badge tone={statusTone(selectedUnit.status)}>{statusLabel(selectedUnit.status)}</Badge>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-md bg-ink-800/60 px-2.5 py-2">
                      <div className="kpi-label">Position</div>
                      <div className="mono mt-0.5 text-slate-200">{selectedUnit.cell_id}</div>
                    </div>
                    <div className="rounded-md bg-ink-800/60 px-2.5 py-2">
                      <div className="kpi-label">Target</div>
                      <div className="mono mt-0.5 text-slate-200">{selectedUnit.target?.cell_id ?? 'none'}</div>
                    </div>
                    <div className="rounded-md bg-ink-800/60 px-2.5 py-2">
                      <div className="kpi-label">Capacity left</div>
                      <div className="mono mt-0.5 text-slate-200">
                        {selectedUnit.remaining_capacity}/{selectedUnit.capacity_cells}
                      </div>
                    </div>
                    <div className="rounded-md bg-ink-800/60 px-2.5 py-2">
                      <div className="kpi-label">Cooldown</div>
                      <div className="mono mt-0.5 text-slate-200">
                        {selectedUnit.cooldown_steps_left > 0 ? `${selectedUnit.cooldown_steps_left} steps` : '—'}
                      </div>
                    </div>
                    <div className="rounded-md bg-ink-800/60 px-2.5 py-2">
                      <div className="kpi-label">Distance</div>
                      <div className="mono mt-0.5 text-slate-200">{fmtDistance(selectedUnit.travel_distance_m)}</div>
                    </div>
                    <div className="rounded-md bg-ink-800/60 px-2.5 py-2">
                      <div className="kpi-label">Treated</div>
                      <div className="mono mt-0.5 text-slate-200">{selectedUnit.treated_cells} cells</div>
                    </div>
                  </div>
                  <p className="rounded-lg border border-tactical/25 bg-tactical/5 px-3 py-2 text-xs leading-relaxed text-tactical-soft">
                    {selectedUnit.explanation}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Limits from resources.csv: {selectedUnit.speed_m_per_min} m/min · capacity {selectedUnit.capacity_cells} cells · cooldown {selectedUnit.cooldown_min} min.
                  </p>
                </>
              ) : (
                <div className="flex items-start gap-2 text-xs leading-relaxed text-slate-500">
                  <Route className="mt-0.5 h-4 w-4 shrink-0" />
                  Select a unit card or click its marker on the map to see its status, target, cooldown, and planning explanation.
                </div>
              )}
            </div>
          </Card>

          <Card title="Cell inspection" icon={<Flame className="h-4 w-4" />}>
            <div className="p-4">
              <CellInspector
                index={selectedCell}
                rows={rows}
                emptyHint="Click a cell during playback to inspect its fire state and containment level."
                footer={selectedCell !== null ? `Cell ${cellIdFromIndex(selectedCell)}` : undefined}
              />
            </div>
          </Card>
        </div>
      </div>

      <Card title="Firefighting units" subtitle={`${units.length} units loaded from the supplied resource table`} icon={<Users className="h-4 w-4" />}>
        <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
          {units.map((unit) => (
            <button
              key={unit.unit_id}
              type="button"
              onClick={() => onSelectUnit(unit.unit_id)}
              aria-pressed={selectedUnitId === unit.unit_id}
              className={`rounded-lg border p-3 text-left transition-colors ${
                selectedUnitId === unit.unit_id
                  ? 'border-tactical/60 bg-tactical/10'
                  : 'border-ink-700 bg-ink-800/40 hover:border-ink-500'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="mono text-sm font-semibold text-slate-100">{unit.unit_id}</span>
                <Badge tone={statusTone(unit.status)}>{statusLabel(unit.status)}</Badge>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-slate-400">
                <span>Position <span className="mono text-slate-200">{unit.cell_id}</span></span>
                <span>Target <span className="mono text-slate-200">{unit.target?.cell_id ?? '—'}</span></span>
                <span>Capacity <span className="mono text-slate-200">{unit.remaining_capacity}/{unit.capacity_cells}</span></span>
                <span>Cooldown <span className="mono text-slate-200">{unit.cooldown_steps_left > 0 ? `${unit.cooldown_steps_left} steps` : 'ready'}</span></span>
                <span>Travel <span className="mono text-slate-200">{fmtDistance(unit.travel_distance_m)}</span></span>
                <span>Treated <span className="mono text-slate-200">{unit.treated_cells}</span></span>
              </div>
              <p className="mt-2 line-clamp-2 text-[11px] leading-relaxed text-slate-500">{unit.explanation}</p>
            </button>
          ))}
          {units.length === 0 && (
            <div className="text-xs text-slate-500">No units are active for this strategy or step.</div>
          )}
        </div>
      </Card>

      {metrics && (
        <div className="text-[11px] text-slate-500">
          Simulation step {metrics.step} · absolute time {fmtMinutes(metrics.step)} after the checkpoint · peak active tracked in summary.
        </div>
      )}
    </div>
  );
}
