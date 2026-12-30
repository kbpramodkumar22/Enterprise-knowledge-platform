import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { EnterpriseDocument } from "../../types/platform";

export interface SpatialNodeSelection {
  kind: "document" | "concept";
  id: string;
  label: string;
  subtitle: string;
}

interface UniverseCanvasProps {
  documents: EnterpriseDocument[];
  onSelectDocument: (docId: string) => void;
  onHoverNode: (node: SpatialNodeSelection | null) => void;
  resetSignal: number;
}

const FORMAT_COLORS: Record<string, number> = {
  PDF: 0xfb7185,
  DOCX: 0x38bdf8,
  XLSX: 0x34d399,
  PPTX: 0xfbbf24,
};

export default function UniverseCanvas({
  documents,
  onSelectDocument,
  onHoverNode,
  resetSignal,
}: UniverseCanvasProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const [webglError, setWebglError] = useState(false);

  useEffect(() => {
    if (controlsRef.current && cameraRef.current) {
      cameraRef.current.position.set(0, 1.8, 8.2);
      controlsRef.current.target.set(0, 0.15, 0);
      controlsRef.current.update();
    }
  }, [resetSignal]);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglError(true);
      return;
    }

    const width = container.clientWidth || window.innerWidth;
    const height = container.clientHeight || window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x040814, 0.032);

    const camera = new THREE.PerspectiveCamera(44, width / height, 0.1, 80);
    camera.position.set(0, 1.8, 8.2);
    cameraRef.current = camera;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.05;
    controls.minDistance = 5.0;
    controls.maxDistance = 13.5;
    controls.minPolarAngle = Math.PI / 4;
    controls.maxPolarAngle = Math.PI / 1.95;
    controls.target.set(0, 0.15, 0);
    controlsRef.current = controls;

    // Studio & volumetric lighting
    scene.add(new THREE.AmbientLight(0x94a3b8, 0.95));
    const keyLight = new THREE.PointLight(0x22d3ee, 36, 26);
    keyLight.position.set(0, 2.8, 2.2);
    scene.add(keyLight);
    const violetLight = new THREE.PointLight(0x8b5cf6, 22, 22);
    violetLight.position.set(-3.5, 1.5, -2.5);
    scene.add(violetLight);
    const warmLight = new THREE.PointLight(0xfbbf24, 14, 18);
    warmLight.position.set(2.8, -1.2, 2.2);
    scene.add(warmLight);

    // Subtle spatial floor grid + grounded multi-ring pedestal
    const gridHelper = new THREE.GridHelper(22, 28, 0x1e3a8a, 0x0f1f44);
    gridHelper.position.y = -2.25;
    const gridMat = gridHelper.material as THREE.Material;
    gridMat.transparent = true;
    gridMat.opacity = 0.35;
    scene.add(gridHelper);

    const pedestalGroup = new THREE.Group();
    pedestalGroup.position.y = -2.18;
    scene.add(pedestalGroup);

    const baseGeo = new THREE.CylinderGeometry(3.1, 3.55, 0.16, 64);
    const baseMat = new THREE.MeshStandardMaterial({
      color: 0x09132b,
      metalness: 0.82,
      roughness: 0.22,
    });
    pedestalGroup.add(new THREE.Mesh(baseGeo, baseMat));

    const disposables: Array<{ dispose: () => void }> = [baseGeo, baseMat];

    [1.8, 2.55, 3.1].forEach((radius, idx) => {
      const rGeo = new THREE.TorusGeometry(radius, 0.022, 16, 96);
      const rMat = new THREE.MeshBasicMaterial({
        color: idx === 1 ? 0x8b5cf6 : 0x22d3ee,
        transparent: true,
        opacity: 0.72,
      });
      const ring = new THREE.Mesh(rGeo, rMat);
      ring.rotation.x = Math.PI / 2;
      ring.position.y = 0.1 + idx * 0.015;
      pedestalGroup.add(ring);
      disposables.push(rGeo, rMat);
    });

    // Substantially larger Central AI Knowledge Core
    const coreGroup = new THREE.Group();
    coreGroup.position.y = 0.35;
    scene.add(coreGroup);

    const outerGeo = new THREE.IcosahedronGeometry(2.05, 2);
    const outerMat = new THREE.MeshBasicMaterial({
      color: 0x38bdf8,
      wireframe: true,
      transparent: true,
      opacity: 0.32,
    });
    const outerSphere = new THREE.Mesh(outerGeo, outerMat);
    coreGroup.add(outerSphere);

    const latticeGeo = new THREE.IcosahedronGeometry(1.56, 1);
    const latticeMat = new THREE.MeshBasicMaterial({
      color: 0x60a5fa,
      wireframe: true,
      transparent: true,
      opacity: 0.52,
    });
    const lattice = new THREE.Mesh(latticeGeo, latticeMat);
    coreGroup.add(lattice);

    const innerGeo = new THREE.SphereGeometry(0.98, 36, 36);
    const innerMat = new THREE.MeshStandardMaterial({
      color: 0x0ea5e9,
      emissive: 0x2563eb,
      emissiveIntensity: 1.5,
      roughness: 0.18,
      metalness: 0.45,
      transparent: true,
      opacity: 0.9,
    });
    const innerCore = new THREE.Mesh(innerGeo, innerMat);
    coreGroup.add(innerCore);

    const halo1Geo = new THREE.TorusGeometry(2.58, 0.018, 16, 110);
    const halo1Mat = new THREE.MeshBasicMaterial({
      color: 0x22d3ee,
      transparent: true,
      opacity: 0.6,
    });
    const halo1 = new THREE.Mesh(halo1Geo, halo1Mat);
    halo1.rotation.x = Math.PI / 2.25;
    halo1.rotation.y = 0.16;
    coreGroup.add(halo1);

    const halo2Geo = new THREE.TorusGeometry(2.95, 0.014, 16, 110);
    const halo2Mat = new THREE.MeshBasicMaterial({
      color: 0x8b5cf6,
      transparent: true,
      opacity: 0.42,
    });
    const halo2 = new THREE.Mesh(halo2Geo, halo2Mat);
    halo2.rotation.x = -Math.PI / 2.6;
    halo2.rotation.y = -0.22;
    coreGroup.add(halo2);

    disposables.push(
      outerGeo,
      outerMat,
      latticeGeo,
      latticeMat,
      innerGeo,
      innerMat,
      halo1Geo,
      halo1Mat,
      halo2Geo,
      halo2Mat
    );

    // Subtle ambient neural particles
    const particleCount = 120;
    const pPositions = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i++) {
      const r = 2.4 + Math.random() * 4.5;
      const a = Math.random() * Math.PI * 2;
      pPositions[i * 3] = Math.cos(a) * r;
      pPositions[i * 3 + 1] = (Math.random() - 0.35) * 4.2;
      pPositions[i * 3 + 2] = Math.sin(a) * r;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(pPositions, 3));
    const pMat = new THREE.PointsMaterial({
      color: 0x38bdf8,
      size: 0.045,
      transparent: true,
      opacity: 0.65,
    });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);
    disposables.push(pGeo, pMat);

    // Connected floating document panels + pathways around the core
    const interactiveMeshes: THREE.Mesh[] = [];
    const pathways: Array<{ pulse: THREE.Mesh; target: THREE.Vector3; phase: number }> = [];

    const visibleDocs = documents.slice(0, 6);
    visibleDocs.forEach((doc, idx) => {
      const angle = (idx / Math.max(visibleDocs.length, 1)) * Math.PI * 2 + 0.35;
      const radius = 3.75;
      const y = idx % 2 === 0 ? 1.05 : -0.35;
      const x = Math.cos(angle) * radius;
      const z = Math.sin(angle) * radius;
      const pos = new THREE.Vector3(x, y, z);

      const color = FORMAT_COLORS[doc.fileFormat] ?? 0x38bdf8;
      const cardGeo = new THREE.BoxGeometry(0.95, 1.2, 0.05);
      const cardMat = new THREE.MeshStandardMaterial({
        color: 0x0c1a3a,
        emissive: color,
        emissiveIntensity: 0.25,
        metalness: 0.45,
        roughness: 0.25,
        transparent: true,
        opacity: 0.9,
      });
      const cardMesh = new THREE.Mesh(cardGeo, cardMat);
      cardMesh.position.copy(pos);
      cardMesh.lookAt(0, y, 0);
      cardMesh.userData = {
        kind: "document",
        id: doc.id,
        label: doc.title,
        subtitle: `${doc.fileFormat} · v${doc.currentVersion} · ${doc.reviewStatus}`,
      } satisfies SpatialNodeSelection;

      const edgeGeo = new THREE.EdgesGeometry(cardGeo);
      const edgeMat = new THREE.LineBasicMaterial({ color });
      cardMesh.add(new THREE.LineSegments(edgeGeo, edgeMat));
      scene.add(cardMesh);
      interactiveMeshes.push(cardMesh);

      const lineGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(0, 0.35, 0),
        pos,
      ]);
      const lineMat = new THREE.LineBasicMaterial({
        color,
        transparent: true,
        opacity: 0.4,
      });
      scene.add(new THREE.Line(lineGeo, lineMat));

      const pulseGeo = new THREE.SphereGeometry(0.05, 10, 10);
      const pulseMat = new THREE.MeshBasicMaterial({ color: 0xe0f2fe });
      const pulse = new THREE.Mesh(pulseGeo, pulseMat);
      scene.add(pulse);
      pathways.push({ pulse, target: pos, phase: idx * 0.28 });

      disposables.push(cardGeo, cardMat, edgeGeo, edgeMat, lineGeo, lineMat, pulseGeo, pulseMat);
    });

    // Raycasting
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let downPos = { x: 0, y: 0 };

    const updatePointer = (e: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    };

    const onMove = (e: PointerEvent) => {
      updatePointer(e);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(interactiveMeshes, false);
      if (hits.length > 0) {
        renderer.domElement.style.cursor = "pointer";
        onHoverNode(hits[0].object.userData as SpatialNodeSelection);
      } else {
        renderer.domElement.style.cursor = "grab";
        onHoverNode(null);
      }
    };

    const onDown = (e: PointerEvent) => {
      downPos = { x: e.clientX, y: e.clientY };
    };

    const onUp = (e: PointerEvent) => {
      if (Math.hypot(e.clientX - downPos.x, e.clientY - downPos.y) > 6) return;
      updatePointer(e);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(interactiveMeshes, false);
      if (hits.length > 0) {
        const data = hits[0].object.userData as SpatialNodeSelection;
        if (data.kind === "document") {
          onSelectDocument(data.id);
        }
      }
    };

    renderer.domElement.addEventListener("pointermove", onMove);
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);

    const resizeObserver = new ResizeObserver(() => {
      const w = container.clientWidth || window.innerWidth;
      const h = container.clientHeight || window.innerHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(container);

    const clock = new THREE.Clock();
    const coreOrigin = new THREE.Vector3(0, 0.35, 0);
    let rafId = 0;

    const animate = () => {
      rafId = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();

      outerSphere.rotation.y = t * 0.1;
      lattice.rotation.y = -t * 0.16;
      halo1.rotation.z = t * 0.08;
      halo2.rotation.z = -t * 0.06;
      particles.rotation.y = t * 0.025;

      pathways.forEach((p) => {
        const alpha = (t * 0.32 + p.phase) % 1;
        p.pulse.position.lerpVectors(coreOrigin, p.target, alpha);
      });

      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointerup", onUp);
      controls.dispose();
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [documents, onSelectDocument, onHoverNode]);

  if (webglError) {
    return (
      <div
        style={{
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--accent-cyan)",
        }}
      >
        AI Knowledge Core (WebGL Unavailable)
      </div>
    );
  }

  return (
    <div
      ref={mountRef}
      data-testid="universe-canvas"
      style={{ width: "100%", height: "100%" }}
    />
  );
}
