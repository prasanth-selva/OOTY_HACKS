import { useCallback, useEffect, useRef, useState } from 'react';
import { api, subscribeSimulation } from '../lib/api';
import type { SimulationConfig, SimulationJob, TraceStep } from '../lib/types';

export function useSimulationRunner() {
  const [job, setJob] = useState<SimulationJob | null>(null);
  const [trace, setTrace] = useState<TraceStep[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unsubscribeRef = useRef<(() => void) | null>(null);

  const cleanup = useCallback(() => {
    unsubscribeRef.current?.();
    unsubscribeRef.current = null;
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const finish = useCallback(async (finished: SimulationJob) => {
    setBusy(false);
    if (finished.status !== 'completed') {
      if (finished.status !== 'cancelled') {
        setError(finished.error ?? 'Simulation failed.');
      }
      return;
    }
    try {
      const payload = await api.simulationTrace(finished.job_id);
      setTrace(payload.steps);
    } catch {
      setTrace(null);
    }
  }, []);

  const run = useCallback(
    async (config: SimulationConfig) => {
      cleanup();
      setBusy(true);
      setError(null);
      setJob(null);
      setTrace(null);
      try {
        const created = await api.createSimulation(config);
        setJob(created);
        if (created.status === 'completed') {
          await finish(created);
          return;
        }
        if (created.status === 'failed' || created.status === 'cancelled') {
          setBusy(false);
          setError(created.error ?? 'Simulation could not start.');
          return;
        }
        unsubscribeRef.current = subscribeSimulation(
          created.job_id,
          (update) => setJob(update),
          (done) => {
            void finish(done);
          },
        );
      } catch (cause) {
        setBusy(false);
        setJob(null);
        setError(cause instanceof Error ? cause.message : 'Could not start the simulation.');
      }
    },
    [cleanup, finish],
  );

  const cancel = useCallback(async () => {
    if (!job || !['queued', 'running'].includes(job.status)) return;
    try {
      const updated = await api.cancelSimulation(job.job_id);
      setJob(updated);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not cancel the simulation.');
    }
  }, [job]);

  const reset = useCallback(() => {
    cleanup();
    setJob(null);
    setTrace(null);
    setError(null);
    setBusy(false);
  }, [cleanup]);

  return { job, trace, busy, error, run, cancel, reset };
}

export function usePlayback(length: number) {
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  useEffect(() => {
    setIndex(0);
    setPlaying(false);
  }, [length]);

  useEffect(() => {
    if (!playing || length <= 1) return;
    const interval = window.setInterval(() => {
      setIndex((current) => {
        if (current >= length - 1) {
          setPlaying(false);
          return current;
        }
        return current + 1;
      });
    }, Math.max(60, 900 / speed));
    return () => window.clearInterval(interval);
  }, [playing, length, speed]);

  const clamped = Math.min(Math.max(0, index), Math.max(0, length - 1));
  return {
    index: clamped,
    setIndex: (value: number) => setIndex(Math.min(Math.max(0, value), Math.max(0, length - 1))),
    playing,
    setPlaying,
    toggle: () => setPlaying((value) => !value),
    speed,
    setSpeed,
    reset: () => {
      setIndex(0);
      setPlaying(false);
    },
  };
}
