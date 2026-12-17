import { useEffect, useRef, type MutableRefObject } from 'react';
import * as THREE from 'three';
import type { PointerState } from '../landing/HyperspaceCanvas';

export interface HeroDataLattice3DProps {
  pointer: MutableRefObject<PointerState>;
  visible: boolean;
  dpr: number;
  onContextLost?: () => void;
}

interface PulseEdge {
  start: THREE.Vector3;
  end: THREE.Vector3;
  speed: number;
  offset: number;
}

const NODE_COUNT = 44;
const PULSE_COUNT = 22;

/**
 * Interactive Three.js 3D relational schema lattice & refracted crystalline core.
 * Loaded lazily via React.lazy inside WebGLStageGuard so dashboard/platform
 * bundles incur 0 KB of Three.js weight.
 */
export function HeroDataLattice3D({
  pointer,
  visible,
  dpr,
  onContextLost,
}: HeroDataLattice3DProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const visibleRef = useRef(visible);
  const startLoopRef = useRef<(() => void) | null>(null);
  visibleRef.current = visible;

  useEffect(() => {
    if (visible) {
      startLoopRef.current?.();
    }
  }, [visible]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const width = host.clientWidth || 1280;
    const height = host.clientHeight || 720;

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x060911, 0.042);

    const camera = new THREE.PerspectiveCamera(46, width / height, 0.1, 100);
    camera.position.set(0, 0.4, 10.5);

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    });
    renderer.setPixelRatio(Math.min(dpr, 2));
    renderer.setSize(width, height, false);
    renderer.domElement.className = 'lx-lattice-canvas';
    renderer.domElement.setAttribute('aria-hidden', 'true');
    host.appendChild(renderer.domElement);

    // Lighting — metallic slate + mineral teal sculptural highlights
    const ambient = new THREE.AmbientLight(0xcbd5e1, 0.55);
    const keyLight = new THREE.DirectionalLight(0x7dd3fc, 1.45);
    keyLight.position.set(5, 6, 7);
    const rimLight = new THREE.DirectionalLight(0x0b7285, 1.1);
    rimLight.position.set(-6, -3, -4);
    scene.add(ambient, keyLight, rimLight);

    const rootGroup = new THREE.Group();
    scene.add(rootGroup);

    // 1. Crystalline Core (Icosahedron + Wireframe Cage)
    const coreGeo = new THREE.IcosahedronGeometry(1.55, 0);
    const coreMat = new THREE.MeshPhysicalMaterial({
      color: 0x0f172a,
      emissive: 0x0b7285,
      emissiveIntensity: 0.28,
      roughness: 0.22,
      metalness: 0.65,
      transparent: true,
      opacity: 0.88,
      flatShading: true,
    });
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);

    const cageGeo = new THREE.IcosahedronGeometry(1.92, 1);
    const cageMat = new THREE.MeshBasicMaterial({
      color: 0x38bdf8,
      wireframe: true,
      transparent: true,
      opacity: 0.24,
    });
    const cageMesh = new THREE.Mesh(cageGeo, cageMat);

    const ringGeo = new THREE.TorusGeometry(3.4, 0.015, 12, 96);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0x475569,
      transparent: true,
      opacity: 0.45,
    });
    const outerRing = new THREE.Mesh(ringGeo, ringMat);
    outerRing.rotation.x = Math.PI * 0.42;
    outerRing.rotation.y = Math.PI * 0.08;

    rootGroup.add(coreMesh, cageMesh, outerRing);

    // 2. Relational Schema Nodes (InstancedMesh)
    const nodePositions: THREE.Vector3[] = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      // Golden spiral distribution across two shells
      const phi = Math.acos(1 - (2 * (i + 0.5)) / NODE_COUNT);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      const radius = i % 3 === 0 ? 4.35 : 3.25;
      const pos = new THREE.Vector3(
        radius * Math.sin(phi) * Math.cos(theta),
        radius * Math.sin(phi) * Math.sin(theta) * 0.68,
        radius * Math.cos(phi),
      );
      nodePositions.push(pos);
    }

    const nodeGeo = new THREE.OctahedronGeometry(0.085, 0);
    const nodeMat = new THREE.MeshBasicMaterial({
      color: 0x7dd3fc,
      transparent: true,
      opacity: 0.85,
    });
    const nodesMesh = new THREE.InstancedMesh(nodeGeo, nodeMat, NODE_COUNT);
    const dummy = new THREE.Object3D();
    nodePositions.forEach((pos, idx) => {
      dummy.position.copy(pos);
      dummy.scale.setScalar(idx % 4 === 0 ? 1.35 : 0.9);
      dummy.updateMatrix();
      nodesMesh.setMatrixAt(idx, dummy.matrix);
    });
    nodesMesh.instanceMatrix.needsUpdate = true;
    rootGroup.add(nodesMesh);

    // 3. Relational Edges (LineSegments) + Travelling Pulses
    const edgeVertices: number[] = [];
    const pulseEdges: PulseEdge[] = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      const a = nodePositions[i];
      // Connect to core or nearest neighbor
      const next = nodePositions[(i + 5) % NODE_COUNT];
      edgeVertices.push(a.x, a.y, a.z, next.x, next.y, next.z);
      if (i % 2 === 0 && pulseEdges.length < PULSE_COUNT) {
        pulseEdges.push({
          start: a,
          end: next,
          speed: 0.28 + (i % 5) * 0.06,
          offset: (i * 0.17) % 1,
        });
      }
      if (i % 4 === 0) {
        edgeVertices.push(a.x, a.y, a.z, 0, 0, 0);
      }
    }

    const edgeGeo = new THREE.BufferGeometry();
    edgeGeo.setAttribute(
      'position',
      new THREE.Float32BufferAttribute(edgeVertices, 3),
    );
    const edgeMat = new THREE.LineBasicMaterial({
      color: 0x334155,
      transparent: true,
      opacity: 0.55,
    });
    const edgeLines = new THREE.LineSegments(edgeGeo, edgeMat);
    rootGroup.add(edgeLines);

    const pulseGeo = new THREE.SphereGeometry(0.055, 8, 8);
    const pulseMat = new THREE.MeshBasicMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.95,
    });
    const pulseMesh = new THREE.InstancedMesh(
      pulseGeo,
      pulseMat,
      pulseEdges.length,
    );
    rootGroup.add(pulseMesh);

    // ResizeObserver keeps canvas crisp
    const resizeObserver =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver((entries) => {
            const entry = entries[0];
            if (!entry) return;
            const w = Math.max(1, Math.round(entry.contentRect.width));
            const h = Math.max(1, Math.round(entry.contentRect.height));
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h, false);
          })
        : null;
    resizeObserver?.observe(host);

    let rafId = 0;
    let disposed = false;
    let targetCamX = 0;
    let targetCamY = 0.4;
    const tempVec = new THREE.Vector3();
    const startTime = performance.now();

    const handleContextLost = (e: Event) => {
      e.preventDefault();
      if (rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
      onContextLost?.();
    };
    renderer.domElement.addEventListener(
      'webglcontextlost',
      handleContextLost,
      false,
    );

    const renderFrame = (now: number) => {
      if (disposed) return;
      if (!visibleRef.current) {
        rafId = 0;
        return;
      }

      const elapsed = (now - startTime) * 0.001;
      coreMesh.rotation.y = elapsed * 0.16;
      coreMesh.rotation.x = Math.sin(elapsed * 0.35) * 0.15;
      cageMesh.rotation.y = -elapsed * 0.11;
      cageMesh.rotation.z = elapsed * 0.06;
      rootGroup.rotation.y = elapsed * 0.055;

      // Damped pointer parallax
      const p = pointer.current;
      targetCamX = (p?.x || 0) * 1.45;
      targetCamY = 0.4 - (p?.y || 0) * 0.95;
      camera.position.x += (targetCamX - camera.position.x) * 0.045;
      camera.position.y += (targetCamY - camera.position.y) * 0.045;
      camera.lookAt(0, 0, 0);

      // Update instanced data pulses
      for (let i = 0; i < pulseEdges.length; i++) {
        const edge = pulseEdges[i];
        const t = (elapsed * edge.speed + edge.offset) % 1;
        tempVec.lerpVectors(edge.start, edge.end, t);
        dummy.position.copy(tempVec);
        dummy.scale.setScalar(0.85 + Math.sin(t * Math.PI) * 0.45);
        dummy.updateMatrix();
        pulseMesh.setMatrixAt(i, dummy.matrix);
      }
      pulseMesh.instanceMatrix.needsUpdate = true;

      renderer.render(scene, camera);
      rafId = window.requestAnimationFrame(renderFrame);
    };

    const startLoop = () => {
      if (!disposed && visibleRef.current && rafId === 0) {
        rafId = window.requestAnimationFrame(renderFrame);
      }
    };
    startLoopRef.current = startLoop;

    if (visibleRef.current) {
      startLoop();
    }

    return () => {
      disposed = true;
      startLoopRef.current = null;
      if (rafId) window.cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      renderer.domElement.removeEventListener(
        'webglcontextlost',
        handleContextLost,
      );

      coreGeo.dispose();
      coreMat.dispose();
      cageGeo.dispose();
      cageMat.dispose();
      ringGeo.dispose();
      ringMat.dispose();
      nodeGeo.dispose();
      nodeMat.dispose();
      edgeGeo.dispose();
      edgeMat.dispose();
      pulseGeo.dispose();
      pulseMat.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [dpr, onContextLost, pointer]);

  return <div ref={hostRef} className="lx-lattice-host" aria-hidden="true" />;
}

export default HeroDataLattice3D;
