import { create } from 'zustand';
import { api } from '../lib/api';
import type { ResourceInfo, ScenarioId, ScenarioInfo } from '../lib/types';

export type Quality = 'high' | 'balanced' | 'low';

interface AppState {
  scenarios: ScenarioInfo[];
  resources: ResourceInfo[];
  scenarioId: ScenarioId;
  cutoffStep: number;
  initStatus: 'idle' | 'loading' | 'ready' | 'error';
  initError: string | null;
  online: boolean;
  quality: Quality;
  reducedMotion: boolean;
  init: () => Promise<void>;
  setScenario: (scenarioId: ScenarioId) => void;
  setCutoff: (cutoffStep: number) => void;
  setOnline: (online: boolean) => void;
  setQuality: (quality: Quality) => void;
}

function storedQuality(): Quality {
  try {
    const value = window.localStorage.getItem('fireline.quality');
    if (value === 'high' || value === 'balanced' || value === 'low') return value;
  } catch {
    // Ignore unavailable storage.
  }
  return 'balanced';
}

function preferredReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export const useAppStore = create<AppState>((set, get) => ({
  scenarios: [],
  resources: [],
  scenarioId: 'CAL01',
  cutoffStep: 42,
  initStatus: 'idle',
  initError: null,
  online: true,
  quality: storedQuality(),
  reducedMotion: preferredReducedMotion(),
  init: async () => {
    if (get().initStatus === 'loading') return;
    set({ initStatus: 'loading', initError: null });
    try {
      const data = await api.scenarios();
      const first = data.scenarios.find((item) => item.scenario_id === get().scenarioId) ?? data.scenarios[0];
      const cutoffs = first?.checkpoints ?? [42];
      const currentCutoff = cutoffs.includes(get().cutoffStep) ? get().cutoffStep : cutoffs[Math.min(2, cutoffs.length - 1)];
      set({
        scenarios: data.scenarios,
        resources: data.resources,
        scenarioId: (first?.scenario_id ?? 'CAL01') as ScenarioId,
        cutoffStep: currentCutoff,
        initStatus: 'ready',
        online: true,
      });
    } catch (error) {
      set({
        initStatus: 'error',
        initError: error instanceof Error ? error.message : 'Failed to load scenarios.',
        online: false,
      });
    }
  },
  setScenario: (scenarioId) => {
    const scenario = get().scenarios.find((item) => item.scenario_id === scenarioId);
    const cutoffs = scenario?.checkpoints ?? [18, 30, 42, 54, 66];
    const cutoffStep = cutoffs.includes(get().cutoffStep) ? get().cutoffStep : cutoffs[Math.min(2, cutoffs.length - 1)];
    set({ scenarioId, cutoffStep });
  },
  setCutoff: (cutoffStep) => set({ cutoffStep }),
  setOnline: (online) => {
    if (get().online !== online) set({ online });
  },
  setQuality: (quality) => {
    try {
      window.localStorage.setItem('fireline.quality', quality);
    } catch {
      // Ignore unavailable storage.
    }
    set({ quality });
  },
}));
