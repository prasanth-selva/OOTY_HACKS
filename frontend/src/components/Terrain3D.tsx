import { useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import type { TerrainPayload } from '../lib/types';
import type { GridLayer } from './GridCanvas';
import {
  emberRamp,
  reliabilityRamp,
  riskRamp,
  terrainColor,
  uncertaintyRamp,
} from '../lib/palette';

const SIZE = 64;

function layerColors(layer: GridLayer, terrain: TerrainPayload): Float32Array {
  const colors = new Float32Array(SIZE * SIZE * 3);
  for (let index = 0; index < SIZE * SIZE; index += 1) {
    let rgba: [number, number, number, number] = terrainColor(
      index,
      terrain.elevation_m,
      terrain.land_cover,
      terrain.burnable,
    );
    if (layer.kind === 'probability') {
      const value = layer.values[index] ?? 0;
      if (value >= (layer.visibleThreshold ?? 0.012)) {
        rgba =
          layer.ramp === 'ember'
            ? emberRamp(Math.min(1, value * 2.2))
            : layer.ramp === 'risk'
              ? riskRamp(Math.min(1, value * 2.5))
              : layer.ramp === 'reliability'
                ? reliabilityRamp(value)
                : uncertaintyRamp(value);
      } else {
        rgba = [rgba[0] * 0.45, rgba[1] * 0.45, rgba[2] * 0.45, 255];
      }
    } else if (layer.kind === 'coverage') {
      rgba =
        layer.coverage[index] > 0
          ? reliabilityRamp(layer.reliability[index] ?? 0)
          : [58, 64, 74, 255];
    } else if (layer.kind === 'fire') {
      const active = (layer.active[index] ?? 0) > 0.25;
      const burned = (layer.burned[index] ?? 0) > 0.5;
      if (active) rgba = [255, 116, 52, 255];
      else if (burned) rgba = [128, 48, 32, 255];
      else rgba = [rgba[0] * 0.6, rgba[1] * 0.6, rgba[2] * 0.6, 255];
    } else if (layer.kind === 'thermal') {
      const value = layer.thermal[index] ?? 0;
      rgba = value > 0.01 ? riskRamp(Math.min(1, value * 1.3)) : [70, 78, 70, 255];
    }
    colors[index * 3] = rgba[0] / 255;
    colors[index * 3 + 1] = rgba[1] / 255;
    colors[index * 3 + 2] = rgba[2] / 255;
  }
  return colors;
}

function TerrainMesh({
  terrain,
  layer,
  rotation,
}: {
  terrain: TerrainPayload;
  layer: GridLayer;
  rotation: { x: number; y: number };
}) {
  const groupRef = useRef<THREE.Group>(null);

  const colors = useMemo(() => layerColors(layer, terrain), [layer, terrain]);

  const geometry = useMemo(() => {
    const geom = new THREE.BufferGeometry();
    const elevations = terrain.elevation_m;
    const min = Math.min(...elevations);
    const max = Math.max(...elevations);
    const span = Math.max(1, max - min);
    const positions = new Float32Array(SIZE * SIZE * 3);
    for (let row = 0; row < SIZE; row += 1) {
      for (let col = 0; col < SIZE; col += 1) {
        const index = row * SIZE + col;
        const height = ((elevations[index] - min) / span) * 7;
        positions[index * 3] = col - SIZE / 2;
        positions[index * 3 + 1] = height;
        positions[index * 3 + 2] = row - SIZE / 2;
      }
    }
    const indices: number[] = [];
    for (let row = 0; row < SIZE - 1; row += 1) {
      for (let col = 0; col < SIZE - 1; col += 1) {
        const a = row * SIZE + col;
        const b = a + 1;
        const c = a + SIZE;
        const d = c + 1;
        indices.push(a, c, b, b, c, d);
      }
    }
    geom.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geom.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geom.setIndex(indices);
    geom.computeVertexNormals();
    return geom;
  }, [terrain.elevation_m, colors]);

  useFrame(() => {
    const group = groupRef.current;
    if (!group) return;
    group.rotation.x = THREE.MathUtils.lerp(group.rotation.x, rotation.x, 0.12);
    group.rotation.y = THREE.MathUtils.lerp(group.rotation.y, rotation.y, 0.12);
  });

  return (
    <group ref={groupRef} rotation={[0.0, 0.0, 0.0]}>
      <mesh geometry={geometry} position={[0, 0, 0]}>
        <meshStandardMaterial vertexColors color="#ffffff" roughness={0.92} metalness={0.05} flatShading={false} />
      </mesh>
      <mesh geometry={geometry} position={[0, 0, 0]} scale={[1.001, 1.001, 1.001]}>
        <meshBasicMaterial color="#0b0d11" wireframe transparent opacity={0.12} />
      </mesh>
    </group>
  );
}

export default function Terrain3D({
  terrain,
  layer,
  label,
}: {
  terrain: TerrainPayload;
  layer: GridLayer;
  label: string;
}) {
  const [rotation, setRotation] = useState({ x: 0.35, y: 0.15 });
  const dragRef = useRef<{ x: number; y: number; rx: number; ry: number } | null>(null);

  return (
    <div
      className="relative aspect-square w-full overflow-hidden rounded-lg border border-ink-700/70 bg-gradient-to-b from-ink-950 to-ink-900"
      role="img"
      aria-label={`3D terrain view: ${label}. Drag to rotate.`}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        dragRef.current = { x: event.clientX, y: event.clientY, rx: rotation.x, ry: rotation.y };
      }}
      onPointerMove={(event) => {
        const drag = dragRef.current;
        if (!drag) return;
        const dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        setRotation({
          x: Math.max(0.05, Math.min(1.25, drag.rx + dy * 0.006)),
          y: drag.ry + dx * 0.006,
        });
      }}
      onPointerUp={() => {
        dragRef.current = null;
      }}
      onPointerCancel={() => {
        dragRef.current = null;
      }}
    >
      <Canvas
        camera={{ position: [0, 58, 68], fov: 42 }}
        dpr={[1, 1.5]}
        gl={{ antialias: true, powerPreference: 'default' }}
      >
        <ambientLight intensity={0.75} />
        <directionalLight position={[-40, 70, 30]} intensity={1.5} color="#fff1e0" />
        <directionalLight position={[45, 30, -35]} intensity={0.45} color="#8fb7ff" />
        <TerrainMesh terrain={terrain} layer={layer} rotation={rotation} />
      </Canvas>
      <div className="pointer-events-none absolute bottom-2 left-2 rounded-md border border-ink-700 bg-ink-900/85 px-2 py-1 text-[10px] text-slate-400">
        Drag to orbit · same data as the 2D grid · vertical scale is exaggerated
      </div>
    </div>
  );
}
