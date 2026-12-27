/**
 * Read-only 3D preview for STL, OBJ and GLB files from the workspace (three.js, loaded only when a
 * model is opened). Rotate by dragging, zoom with the wheel, reset with the button or `R`. Renders
 * on demand: no frames are drawn while nothing moves.
 */
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";

export interface ModelHandle {
  rotateBy: (dx: number, dy: number) => void;
  zoomBy: (factor: number) => void;
  reset: () => void;
}

export async function parseModel(name: string, data: ArrayBuffer): Promise<THREE.Object3D> {
  const ext = name.split(".").pop()?.toLowerCase();
  const material = new THREE.MeshStandardMaterial({ color: 0x7dd3fc, metalness: 0.15, roughness: 0.55, flatShading: true });
  if (ext === "stl") return new THREE.Mesh(new STLLoader().parse(data), material);
  if (ext === "obj") {
    const g = new OBJLoader().parse(new TextDecoder().decode(data));
    g.traverse((o) => {
      if (o instanceof THREE.Mesh) o.material = material;
    });
    return g;
  }
  if (ext === "glb") {
    return new Promise((resolve, reject) => new GLTFLoader().parse(data, "", (gltf) => resolve(gltf.scene), (e) => reject(e instanceof Error ? e : new Error(String(e)))));
  }
  throw new Error("Only STL, OBJ and GLB models can be previewed.");
}

export const ModelViewer = forwardRef<ModelHandle, { name: string; data: ArrayBuffer }>(function ModelViewer({ name, data }, ref) {
  const host = useRef<HTMLDivElement>(null);
  const api = useRef<ModelHandle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<string>("");
  useImperativeHandle(ref, () => ({
    rotateBy: (dx, dy) => api.current?.rotateBy(dx, dy),
    zoomBy: (f) => api.current?.zoomBy(f),
    reset: () => api.current?.reset(),
  }));

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let disposed = false;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setError("3D preview needs WebGL, which is not available here.");
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    renderer.setSize(el.clientWidth, el.clientHeight);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, el.clientWidth / el.clientHeight, 0.01, 1000);
    scene.add(new THREE.HemisphereLight(0xdbeafe, 0x0b1323, 1.3));
    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(3, 4, 5);
    scene.add(key);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    const render = () => renderer.render(scene, camera);
    controls.addEventListener("change", render);
    let home = { pos: new THREE.Vector3(0, 0, 3), target: new THREE.Vector3() };
    const reset = () => {
      camera.position.copy(home.pos);
      controls.target.copy(home.target);
      controls.update();
      render();
    };
    api.current = {
      rotateBy: (dx, dy) => {
        const offset = camera.position.clone().sub(controls.target);
        const sph = new THREE.Spherical().setFromVector3(offset);
        sph.theta -= dx;
        sph.phi = Math.min(Math.PI - 0.05, Math.max(0.05, sph.phi - dy));
        camera.position.copy(controls.target).add(new THREE.Vector3().setFromSpherical(sph));
        controls.update();
        render();
      },
      zoomBy: (f) => {
        const offset = camera.position.clone().sub(controls.target).multiplyScalar(1 / f);
        camera.position.copy(controls.target).add(offset);
        controls.update();
        render();
      },
      reset,
    };
    const ro = new ResizeObserver(() => {
      renderer.setSize(el.clientWidth, el.clientHeight);
      camera.aspect = el.clientWidth / Math.max(1, el.clientHeight);
      camera.updateProjectionMatrix();
      render();
    });
    ro.observe(el);
    parseModel(name, data)
      .then((obj) => {
        if (disposed) return;
        const box = new THREE.Box3().setFromObject(obj);
        const size = box.getSize(new THREE.Vector3());
        const centre = box.getCenter(new THREE.Vector3());
        obj.position.sub(centre);
        scene.add(obj);
        const r = Math.max(size.x, size.y, size.z) || 1;
        home = { pos: new THREE.Vector3(r * 1.1, r * 0.8, r * 1.6), target: new THREE.Vector3() };
        camera.near = r / 100;
        camera.far = r * 100;
        camera.updateProjectionMatrix();
        let tris = 0;
        obj.traverse((o) => {
          if (o instanceof THREE.Mesh) {
            const g = o.geometry as THREE.BufferGeometry;
            tris += (g.index ? g.index.count : g.attributes.position?.count ?? 0) / 3;
          }
        });
        setStats(`${Math.round(tris).toLocaleString()} triangles · ${size.x.toFixed(1)} × ${size.y.toFixed(1)} × ${size.z.toFixed(1)} units`);
        reset();
      })
      .catch((e: unknown) => !disposed && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      disposed = true;
      ro.disconnect();
      controls.dispose();
      scene.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          o.geometry.dispose();
          (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m.dispose());
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
      api.current = null;
    };
  }, [name, data]);

  return (
    <div className="relative">
      <div
        ref={host}
        className="h-[26rem] w-full overflow-hidden rounded-md border border-line-1 bg-[radial-gradient(circle_at_50%_40%,#10203a,#060b15)]"
        tabIndex={0}
        aria-label={`3D preview of ${name}. Drag to rotate, scroll to zoom, R to reset.`}
        onKeyDown={(e) => {
          if (e.key === "r" || e.key === "R") api.current?.reset();
          if (e.key === "ArrowLeft") api.current?.rotateBy(-0.15, 0);
          if (e.key === "ArrowRight") api.current?.rotateBy(0.15, 0);
          if (e.key === "ArrowUp") api.current?.rotateBy(0, -0.15);
          if (e.key === "ArrowDown") api.current?.rotateBy(0, 0.15);
        }}
        data-testid="model-viewer"
      />
      {error ? <p className="mt-2 text-sm text-err">{error}</p> : <p className="mt-2 font-mono text-[0.7rem] text-text-3">{stats || "Loading model…"}</p>}
    </div>
  );
});
