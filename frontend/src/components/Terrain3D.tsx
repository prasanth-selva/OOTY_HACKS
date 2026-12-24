import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { Box, Focus, Minus, Move3D, Plus, RotateCcw } from 'lucide-react';
import type { TerrainPayload, UnitState } from '../lib/types';
import type { GridLayer } from './GridCanvas';
import { buildSurfaceImage } from '../lib/gis/surface';
import { sampleBicubicBounded, sampleBilinear } from '../lib/gis/interpolation';
import { GRID_SIZE } from '../lib/gis/types';
import { useAppStore } from '../store/useAppStore';

interface CameraState {
  azimuth: number;
  elevation: number;
  distance: number;
  panX: number;
  panZ: number;
}

const DEFAULT_CAMERA: CameraState = { azimuth: -0.72, elevation: 0.72, distance: 78, panX: 0, panZ: 0 };

function CameraRig({ state }: { state: CameraState }) {
  const { camera } = useThree();
  useEffect(() => {
    const horizontal = Math.cos(state.elevation) * state.distance;
    camera.position.set(
      state.panX + Math.sin(state.azimuth) * horizontal,
      Math.sin(state.elevation) * state.distance,
      state.panZ + Math.cos(state.azimuth) * horizontal,
    );
    camera.lookAt(state.panX, 1.5, state.panZ);
    if (camera instanceof THREE.OrthographicCamera) {
      camera.zoom = 1.12 * (78 / state.distance);
      camera.updateProjectionMatrix();
    }
  }, [camera, state]);
  return null;
}

function useTerrainTexture(terrain: TerrainPayload, layer: GridLayer, resolution: number) {
  const texture = useMemo(() => {
    const product = buildSurfaceImage(terrain, layer, resolution, false);
    const canvas = document.createElement('canvas');
    canvas.width = resolution;
    canvas.height = resolution;
    canvas.getContext('2d')?.putImageData(product.image, 0, 0);
    const result = new THREE.CanvasTexture(canvas);
    result.colorSpace = THREE.SRGBColorSpace;
    result.anisotropy = 4;
    result.wrapS = THREE.ClampToEdgeWrapping;
    result.wrapT = THREE.ClampToEdgeWrapping;
    result.needsUpdate = true;
    return result;
  }, [layer, resolution, terrain]);
  useEffect(() => () => texture.dispose(), [texture]);
  return texture;
}

function buildTerrainGeometry(terrain: TerrainPayload, resolution: number, exaggeration: number) {
  const geometry = new THREE.BufferGeometry();
  const min = Math.min(...terrain.elevation_m);
  const positions = new Float32Array(resolution * resolution * 3);
  const uvs = new Float32Array(resolution * resolution * 2);
  for (let row = 0; row < resolution; row += 1) {
    const gy = (row / (resolution - 1)) * (GRID_SIZE - 1);
    for (let col = 0; col < resolution; col += 1) {
      const gx = (col / (resolution - 1)) * (GRID_SIZE - 1);
      const index = row * resolution + col;
      positions[index * 3] = gx - (GRID_SIZE - 1) / 2;
      positions[index * 3 + 1] = ((sampleBicubicBounded(terrain.elevation_m, gx, gy) - min) / 100) * exaggeration;
      positions[index * 3 + 2] = gy - (GRID_SIZE - 1) / 2;
      uvs[index * 2] = col / (resolution - 1);
      uvs[index * 2 + 1] = 1 - row / (resolution - 1);
    }
  }
  const indices: number[] = [];
  for (let row = 0; row < resolution - 1; row += 1) {
    for (let col = 0; col < resolution - 1; col += 1) {
      const a = row * resolution + col;
      const b = a + 1;
      const c = a + resolution;
      indices.push(a, c, b, b, c, c + 1);
    }
  }
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function Vegetation({ terrain, quality, exaggeration }: { terrain: TerrainPayload; quality: 'high' | 'balanced' | 'low'; exaggeration: number }) {
  const maxCount = quality === 'high' ? 720 : quality === 'balanced' ? 360 : 140;
  const candidates = useMemo(() => {
    const min = Math.min(...terrain.elevation_m);
    const points: { x: number; y: number; z: number; scale: number }[] = [];
    const stride = quality === 'high' ? 2 : quality === 'balanced' ? 3 : 5;
    for (let row = 0; row < GRID_SIZE; row += stride) {
      for (let col = 0; col < GRID_SIZE; col += stride) {
        const index = row * GRID_SIZE + col;
        if ((terrain.land_cover[index] ?? 3) > 1 || (terrain.fuel_density[index] ?? 0) < 0.42) continue;
        points.push({
          x: col - (GRID_SIZE - 1) / 2,
          y: ((terrain.elevation_m[index] - min) / 100) * exaggeration + 0.35,
          z: row - (GRID_SIZE - 1) / 2,
          scale: 0.35 + terrain.fuel_density[index] * 0.55,
        });
      }
    }
    return points.slice(0, maxCount);
  }, [exaggeration, maxCount, quality, terrain]);
  const ref = useRef<THREE.InstancedMesh>(null);
  useEffect(() => {
    if (!ref.current) return;
    const matrix = new THREE.Matrix4();
    const quaternion = new THREE.Quaternion();
    for (let index = 0; index < candidates.length; index += 1) {
      const item = candidates[index];
      matrix.compose(new THREE.Vector3(item.x, item.y, item.z), quaternion, new THREE.Vector3(item.scale, item.scale, item.scale));
      ref.current.setMatrixAt(index, matrix);
    }
    ref.current.instanceMatrix.needsUpdate = true;
  }, [candidates]);
  return (
    <instancedMesh ref={ref} args={[undefined, undefined, candidates.length]} castShadow={quality === 'high'}>
      <coneGeometry args={[0.18, 0.9, 5]} />
      <meshStandardMaterial color="#315b3a" roughness={1} />
    </instancedMesh>
  );
}

function FirePoints({ layer, terrain, exaggeration }: { layer: GridLayer; terrain: TerrainPayload; exaggeration: number }) {
  const geometry = useMemo(() => {
    const points: number[] = [];
    if (layer.kind !== 'fire') return new THREE.BufferGeometry();
    const min = Math.min(...terrain.elevation_m);
    for (let index = 0; index < layer.active.length; index += 1) {
      if ((layer.active[index] ?? 0) <= 0.25) continue;
      const x = index % GRID_SIZE;
      const z = Math.floor(index / GRID_SIZE);
      points.push(x - 31.5, ((terrain.elevation_m[index] - min) / 100) * exaggeration + 0.55, z - 31.5);
    }
    const result = new THREE.BufferGeometry();
    result.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
    return result;
  }, [exaggeration, layer, terrain]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return (
    <points geometry={geometry}>
      <pointsMaterial color="#ff6a2c" size={0.9} transparent opacity={0.9} sizeAttenuation />
    </points>
  );
}

function Units({ units, terrain, exaggeration }: { units: UnitState[]; terrain: TerrainPayload; exaggeration: number }) {
  const min = Math.min(...terrain.elevation_m);
  return (
    <group>
      {units.map((unit) => {
        const elevation = sampleBilinear(terrain.elevation_m, unit.x, unit.y);
        const y = ((elevation - min) / 100) * exaggeration + 0.75;
        return (
          <group key={unit.unit_id} position={[unit.x - 31.5, y, unit.y - 31.5]}>
            <mesh rotation={[Math.PI, 0, 0]}>
              <coneGeometry args={[0.48, 1.2, 4]} />
              <meshStandardMaterial color={unit.status === 'cooling_down' ? '#94a3b8' : unit.status === 'suppressing' ? '#f3d18a' : '#4cc4dc'} emissive="#163a42" emissiveIntensity={0.45} />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}

function TerrainScene({ terrain, layer, units, quality, exaggeration }: { terrain: TerrainPayload; layer: GridLayer; units: UnitState[]; quality: 'high' | 'balanced' | 'low'; exaggeration: number }) {
  const meshResolution = quality === 'high' ? 128 : quality === 'balanced' ? 88 : 56;
  const textureResolution = quality === 'high' ? 1024 : quality === 'balanced' ? 512 : 256;
  const texture = useTerrainTexture(terrain, layer, textureResolution);
  const geometry = useMemo(() => buildTerrainGeometry(terrain, meshResolution, exaggeration), [exaggeration, meshResolution, terrain]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return (
    <group position={[0, 0, 0]}>
      <mesh geometry={geometry} receiveShadow castShadow={quality !== 'low'}>
        <meshStandardMaterial map={texture} roughness={0.96} metalness={0} />
      </mesh>
      <mesh position={[0, -1.15, 0]} receiveShadow>
        <boxGeometry args={[63, 2.3, 63]} />
        <meshStandardMaterial color="#3d3528" roughness={1} />
      </mesh>
      <Vegetation terrain={terrain} quality={quality} exaggeration={exaggeration} />
      <FirePoints layer={layer} terrain={terrain} exaggeration={exaggeration} />
      <Units units={units} terrain={terrain} exaggeration={exaggeration} />
    </group>
  );
}

export default function Terrain3D({ terrain, layer, label, units = [] }: { terrain: TerrainPayload; layer: GridLayer; label: string; units?: UnitState[] }) {
  const quality = useAppStore((state) => state.quality);
  const [camera, setCamera] = useState(DEFAULT_CAMERA);
  const [cameraMode, setCameraMode] = useState<'perspective' | 'orthographic'>('perspective');
  const [exaggeration, setExaggeration] = useState(1);
  const dragRef = useRef<{ x: number; y: number; camera: CameraState; pan: boolean } | null>(null);
  const controlClass = 'flex h-8 w-8 items-center justify-center rounded-md border border-white/10 bg-[#111812]/90 text-slate-200 shadow-lg transition hover:border-[#c9b982]/60 hover:text-[#f2e7c4]';
  return (
    <div
      className="relative h-[min(62vh,560px)] min-h-[360px] w-full overflow-hidden rounded-lg border border-[#59604d]/70 bg-[#111811] sm:h-[min(68vh,760px)]"
      role="img"
      aria-label={`3D digital twin: ${label}. Drag to orbit, shift-drag to pan, wheel to zoom.`}
      onContextMenu={(event) => event.preventDefault()}
      onWheel={(event) => { event.preventDefault(); setCamera((value) => ({ ...value, distance: Math.max(42, Math.min(118, value.distance + event.deltaY * 0.06)) })); }}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        dragRef.current = { x: event.clientX, y: event.clientY, camera, pan: event.shiftKey || event.button === 2 };
      }}
      onPointerMove={(event) => {
        const drag = dragRef.current;
        if (!drag) return;
        const dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        if (drag.pan) setCamera({ ...drag.camera, panX: drag.camera.panX - dx * 0.045, panZ: drag.camera.panZ - dy * 0.045 });
        else setCamera({ ...drag.camera, azimuth: drag.camera.azimuth - dx * 0.006, elevation: Math.max(0.2, Math.min(1.25, drag.camera.elevation + dy * 0.005)) });
      }}
      onPointerUp={() => { dragRef.current = null; }}
      onPointerCancel={() => { dragRef.current = null; }}
    >
      <Canvas
        key={cameraMode}
        orthographic={cameraMode === 'orthographic'}
        camera={cameraMode === 'orthographic' ? { position: [45, 50, 45], zoom: 1.1, near: 0.1, far: 300 } : { position: [45, 50, 45], fov: 42, near: 0.1, far: 300 }}
        dpr={quality === 'high' ? [1, 1.75] : quality === 'balanced' ? [1, 1.4] : [1, 1]}
        gl={{ antialias: true, powerPreference: quality === 'high' ? 'high-performance' : 'default' }}
        shadows={quality === 'high'}
      >
        <color attach="background" args={['#111811']} />
        <fog attach="fog" args={['#111811', 78, 145]} />
        <hemisphereLight intensity={1.15} color="#d8d6b8" groundColor="#273326" />
        <directionalLight position={[-34, 58, 26]} intensity={2.1} color="#fff0ca" castShadow={quality === 'high'} />
        <directionalLight position={[42, 22, -34]} intensity={0.42} color="#8db5c0" />
        <CameraRig state={camera} />
        <TerrainScene terrain={terrain} layer={layer} units={units} quality={quality} exaggeration={exaggeration} />
      </Canvas>
      <div className="absolute left-2 top-2 z-10 flex flex-col gap-1.5">
        <button type="button" className={controlClass} onClick={() => setCamera((value) => ({ ...value, distance: Math.max(42, value.distance - 9) }))} aria-label="Zoom 3D terrain in"><Plus className="h-4 w-4" /></button>
        <button type="button" className={controlClass} onClick={() => setCamera((value) => ({ ...value, distance: Math.min(118, value.distance + 9) }))} aria-label="Zoom 3D terrain out"><Minus className="h-4 w-4" /></button>
        <button type="button" className={controlClass} onClick={() => setCamera(DEFAULT_CAMERA)} aria-label="Fit terrain"><Focus className="h-4 w-4" /></button>
        <button type="button" className={controlClass} onClick={() => setCamera(DEFAULT_CAMERA)} aria-label="Reset 3D terrain"><RotateCcw className="h-4 w-4" /></button>
      </div>
      <div className="absolute right-2 top-12 z-10 flex items-center gap-1 rounded-md border border-white/10 bg-[#111812]/92 p-1 shadow-lg">
        <button type="button" className={`rounded px-2 py-1 text-[10px] ${cameraMode === 'perspective' ? 'bg-[#c9b982] text-[#171910]' : 'text-slate-300'}`} onClick={() => setCameraMode('perspective')}><Move3D className="mr-1 inline h-3 w-3" /> Perspective</button>
        <button type="button" className={`rounded px-2 py-1 text-[10px] ${cameraMode === 'orthographic' ? 'bg-[#c9b982] text-[#171910]' : 'text-slate-300'}`} onClick={() => setCameraMode('orthographic')}><Box className="mr-1 inline h-3 w-3" /> Orthographic</button>
      </div>
      <label className="absolute bottom-2 right-2 z-10 rounded-md border border-white/10 bg-[#111812]/92 px-2 py-1.5 text-[10px] text-slate-300 shadow-lg">
        Vertical exaggeration {exaggeration.toFixed(2)}×
        <input className="ml-2 w-20 align-middle accent-[#c9b982]" type="range" min="0.5" max="2" step="0.25" value={exaggeration} onChange={(event) => setExaggeration(Number(event.target.value))} />
      </label>
      <div className="pointer-events-none absolute bottom-2 left-2 z-10 max-w-[70%] rounded-md border border-white/10 bg-[#111812]/88 px-2 py-1 text-[10px] text-slate-400">
        6.4 km synthetic extent · vegetation symbols indicate fuel/cover density, not surveyed trees
      </div>
    </div>
  );
}
