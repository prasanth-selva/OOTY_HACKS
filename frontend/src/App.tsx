import { useEffect, useRef } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import gsap from 'gsap';
import { Layout } from './components/Layout';
import { useAppStore } from './store/useAppStore';
import { MissionControl } from './pages/MissionControl';
import { TerrainIntelligence } from './pages/TerrainIntelligence';
import { PredictiveIntelligence } from './pages/PredictiveIntelligence';
import { BlackoutCommand } from './pages/BlackoutCommand';
import { ContainmentOps } from './pages/ContainmentOps';
import { SimulationLab } from './pages/SimulationLab';
import { StrategyComparison } from './pages/StrategyComparison';
import { AdaptionLab } from './pages/AdaptionLab';
import { EvaluationCenter } from './pages/EvaluationCenter';
import { TechnicalReports } from './pages/TechnicalReports';

function PageTransition({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const containerRef = useRef<HTMLDivElement>(null);
  const reducedMotion = useAppStore((state) => state.reducedMotion);

  useEffect(() => {
    const element = containerRef.current;
    if (!element || reducedMotion) return;
    const context = gsap.context(() => {
      gsap.fromTo(
        element,
        { opacity: 0, y: 8 },
        { opacity: 1, y: 0, duration: 0.32, ease: 'power2.out', clearProps: 'transform' },
      );
    }, element);
    return () => context.revert();
  }, [location.pathname, reducedMotion]);

  return (
    <div ref={containerRef} className="space-y-4">
      {children}
    </div>
  );
}

export function App() {
  const location = useLocation();
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route
          index
          element={
            <PageTransition>
              <MissionControl />
            </PageTransition>
          }
        />
        <Route
          path="terrain"
          element={
            <PageTransition>
              <TerrainIntelligence />
            </PageTransition>
          }
        />
        <Route
          path="predictive"
          element={
            <PageTransition>
              <PredictiveIntelligence />
            </PageTransition>
          }
        />
        <Route
          path="blackout"
          element={
            <PageTransition>
              <BlackoutCommand />
            </PageTransition>
          }
        />
        <Route
          path="containment"
          element={
            <PageTransition>
              <ContainmentOps />
            </PageTransition>
          }
        />
        <Route
          path="simulation"
          element={
            <PageTransition>
              <SimulationLab />
            </PageTransition>
          }
        />
        <Route
          path="strategies"
          element={
            <PageTransition>
              <StrategyComparison />
            </PageTransition>
          }
        />
        <Route
          path="adaption"
          element={
            <PageTransition>
              <AdaptionLab />
            </PageTransition>
          }
        />
        <Route
          path="evaluation"
          element={
            <PageTransition>
              <EvaluationCenter />
            </PageTransition>
          }
        />
        <Route
          path="reports"
          element={
            <PageTransition>
              <TechnicalReports />
            </PageTransition>
          }
        />
        <Route path="*" element={<Navigate to="/" replace state={{ from: location.pathname }} />} />
      </Route>
    </Routes>
  );
}
